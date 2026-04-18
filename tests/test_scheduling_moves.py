"""Frozen move suggestion runs: record, guarded apply, expiry."""

from datetime import date
from decimal import Decimal

import pytest

from helpers import ACTOR
from helpers import make_imbalanced_lab as _lab
from helpers import make_technician as make_tech
from truemark.errors import BlockedError, ConflictError, ValidationError
from truemark.jobs import get_job
from truemark.scheduling_moves import (
    MoveLine,
    MoveRun,
    apply_move_line,
    apply_move_run,
    expire_move_runs,
    get_move_run,
    list_move_lines,
    list_move_runs,
    move_run_summary,
    record_move_run,
)
from truemark.store import Store
from truemark.workload_balance import apply_rebalance

ON = "2026-12-19"


def _move_by_hand(store: Store, job_id: int, technician_id: int) -> None:
    apply_rebalance(
        store,
        actor=ACTOR,
        job_id=job_id,
        to_technician_id=technician_id,
        moved_on=ON,
        reason="moved by hand first",
    )


def _run(store: Store, code: str = "RUN-1", valid_days: int = 7) -> MoveRun:
    return record_move_run(store, actor=ACTOR, code=code, as_of=ON, valid_days=valid_days)


def _first_line(store: Store, run_id: int) -> MoveLine:
    return list_move_lines(store, run_id)[0]


def _apply(store: Store, line_id: int, on: str, reason: str) -> MoveLine:
    return apply_move_line(store, actor=ACTOR, line_id=line_id, on=on, reason=reason)


def test_record_freezes_suggestions_with_expiry(store: Store) -> None:
    loaded, idle, _jobs = _lab(store)
    run = _run(store, valid_days=3)
    assert run.status == "open"
    assert run.expires_on == date(2026, 12, 22)
    lines = list_move_lines(store, run.id)
    assert lines
    assert all(line.from_technician_id == loaded for line in lines)
    assert all(line.to_technician_id == idle for line in lines)
    assert all(line.estimated_minutes == 60 for line in lines)
    assert all(line.backlog_weeks_saved == Decimal("0.5") for line in lines)
    assert [row.code for row in list_move_runs(store, status="open")] == ["RUN-1"]


def test_record_refusals(store: Store) -> None:
    _lab(store)
    _run(store)
    with pytest.raises(ConflictError, match="already recorded"):
        _run(store)
    with pytest.raises(ValidationError, match="valid_days"):
        _run(store, "RUN-2", valid_days=31)
    with pytest.raises(ValidationError, match="unknown move run status"):
        list_move_runs(store, status="bogus")


def test_record_without_improving_moves_refused(store: Store) -> None:
    make_tech(store, code="T-SOLO")
    with pytest.raises(BlockedError, match="no improving moves"):
        _run(store, "RUN-0")


def test_apply_line_moves_job_and_links_rebalance(store: Store) -> None:
    _loaded, idle, _jobs = _lab(store)
    run = _run(store)
    line = _first_line(store, run.id)
    applied = _apply(store, line.id, "2026-12-20", "level the queue")
    assert applied.status == "applied"
    assert applied.rebalance_move_id is not None
    assert get_job(store, line.job_id).technician_id == idle
    with pytest.raises(ConflictError, match="already applied"):
        _apply(store, line.id, ON, "again")


def test_apply_line_stale_source_refused(store: Store) -> None:
    _loaded, idle, _jobs = _lab(store)
    run = _run(store)
    line = _first_line(store, run.id)
    _move_by_hand(store, line.job_id, idle)
    with pytest.raises(BlockedError, match="no longer sits"):
        _apply(store, line.id, ON, "stale")


def test_apply_run_skips_stale_and_closes(store: Store) -> None:
    _loaded, idle, _jobs = _lab(store)
    run = _run(store)
    first = _first_line(store, run.id)
    _move_by_hand(store, first.job_id, idle)
    outcome = apply_move_run(store, actor=ACTOR, run_id=run.id, on=ON, reason="weekly level")
    assert outcome.applied + outcome.skipped == len(outcome.lines)
    assert outcome.skipped >= 1
    assert get_move_run(store, run.id).status == "closed"
    summary = move_run_summary(store)
    assert summary.closed_runs == 1
    assert summary.applied_lines == outcome.applied
    assert summary.skipped_lines == outcome.skipped
    assert summary.applied_minutes == 60 * outcome.applied


def test_expired_run_refuses_apply_and_expires(store: Store) -> None:
    _lab(store)
    run = _run(store, valid_days=2)
    line = _first_line(store, run.id)
    with pytest.raises(BlockedError, match="expired on 2026-12-21"):
        _apply(store, line.id, "2026-12-22", "late")
    with pytest.raises(ValidationError, match="predates"):
        _apply(store, line.id, "2026-12-18", "early")
    expired = expire_move_runs(store, actor=ACTOR, as_of="2026-12-22")
    assert [row.code for row in expired] == ["RUN-1"]
    assert get_move_run(store, run.id).status == "expired"
    assert all(row.status == "expired" for row in list_move_lines(store, run.id))
    assert expire_move_runs(store, actor=ACTOR, as_of="2026-12-23") == []
