"""Frozen move suggestion runs: record, guarded apply, expiry."""

from datetime import date
from decimal import Decimal

import pytest

from helpers import ACTOR, make_customer, make_instrument
from helpers import make_technician as make_tech
from truemark.capacity import set_weekly_capacity
from truemark.errors import BlockedError, ConflictError, ValidationError
from truemark.jobs import create_job, get_job
from truemark.scheduling_moves import (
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


def _lab(store: Store) -> tuple[int, int, list[int]]:
    """T-A loaded with three 60-minute jobs, T-B idle."""
    customer = make_customer(store)
    instrument = make_instrument(store, customer.id)
    loaded = make_tech(store, code="T-A")
    idle = make_tech(store, code="T-B")
    set_weekly_capacity(store, actor=ACTOR, technician_id=loaded.id, weekly_capacity_minutes=120)
    job_ids = []
    for index, promised in enumerate(("2026-12-20", "2026-12-22", "2026-12-24")):
        job = create_job(
            store,
            actor=ACTOR,
            code=f"JOB-{index}",
            instrument_id=instrument.id,
            received_on="2026-12-18",
            technician_id=loaded.id,
            promised_on=promised,
        )
        job_ids.append(job.id)
    return loaded.id, idle.id, job_ids


def test_record_freezes_suggestions_with_expiry(store: Store) -> None:
    loaded, idle, _jobs = _lab(store)
    run = record_move_run(store, actor=ACTOR, code="RUN-1", as_of=ON, valid_days=3)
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
    record_move_run(store, actor=ACTOR, code="RUN-1", as_of=ON)
    with pytest.raises(ConflictError, match="already recorded"):
        record_move_run(store, actor=ACTOR, code="RUN-1", as_of=ON)
    with pytest.raises(ValidationError, match="valid_days"):
        record_move_run(store, actor=ACTOR, code="RUN-2", as_of=ON, valid_days=31)
    with pytest.raises(ValidationError, match="unknown move run status"):
        list_move_runs(store, status="bogus")


def test_record_without_improving_moves_refused(store: Store) -> None:
    make_tech(store, code="T-SOLO")
    with pytest.raises(BlockedError, match="no improving moves"):
        record_move_run(store, actor=ACTOR, code="RUN-0", as_of=ON)


def test_apply_line_moves_job_and_links_rebalance(store: Store) -> None:
    _loaded, idle, _jobs = _lab(store)
    run = record_move_run(store, actor=ACTOR, code="RUN-1", as_of=ON)
    line = list_move_lines(store, run.id)[0]
    applied = apply_move_line(
        store, actor=ACTOR, line_id=line.id, on="2026-12-20", reason="level the queue"
    )
    assert applied.status == "applied"
    assert applied.rebalance_move_id is not None
    assert get_job(store, line.job_id).technician_id == idle
    with pytest.raises(ConflictError, match="already applied"):
        apply_move_line(store, actor=ACTOR, line_id=line.id, on=ON, reason="again")


def test_apply_line_stale_source_refused(store: Store) -> None:
    _loaded, idle, _jobs = _lab(store)
    run = record_move_run(store, actor=ACTOR, code="RUN-1", as_of=ON)
    line = list_move_lines(store, run.id)[0]
    apply_rebalance(
        store,
        actor=ACTOR,
        job_id=line.job_id,
        to_technician_id=idle,
        moved_on=ON,
        reason="moved by hand first",
    )
    with pytest.raises(BlockedError, match="no longer sits"):
        apply_move_line(store, actor=ACTOR, line_id=line.id, on=ON, reason="stale")


def test_apply_run_skips_stale_and_closes(store: Store) -> None:
    _loaded, idle, _jobs = _lab(store)
    run = record_move_run(store, actor=ACTOR, code="RUN-1", as_of=ON)
    first = list_move_lines(store, run.id)[0]
    apply_rebalance(
        store,
        actor=ACTOR,
        job_id=first.job_id,
        to_technician_id=idle,
        moved_on=ON,
        reason="moved by hand first",
    )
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
    run = record_move_run(store, actor=ACTOR, code="RUN-1", as_of=ON, valid_days=2)
    line = list_move_lines(store, run.id)[0]
    with pytest.raises(BlockedError, match="expired on 2026-12-21"):
        apply_move_line(store, actor=ACTOR, line_id=line.id, on="2026-12-22", reason="late")
    with pytest.raises(ValidationError, match="predates"):
        apply_move_line(store, actor=ACTOR, line_id=line.id, on="2026-12-18", reason="early")
    expired = expire_move_runs(store, actor=ACTOR, as_of="2026-12-22")
    assert [row.code for row in expired] == ["RUN-1"]
    assert get_move_run(store, run.id).status == "expired"
    assert all(row.status == "expired" for row in list_move_lines(store, run.id))
    assert expire_move_runs(store, actor=ACTOR, as_of="2026-12-23") == []
