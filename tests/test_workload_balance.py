"""Workload balancing: tiers, suggestions, guarded apply."""

from decimal import Decimal

import pytest

from helpers import ACTOR, make_customer, make_instrument
from helpers import make_technician as make_tech
from truemark.capacity import set_weekly_capacity
from truemark.errors import ConflictError
from truemark.jobs import create_job, get_job
from truemark.jobs_lifecycle import transition_job
from truemark.specs import JobStatus
from truemark.store import Store
from truemark.technicians import set_technician_active
from truemark.workload_balance import (
    apply_rebalance,
    balance_report,
    list_rebalance_moves,
    rebalance_suggestions,
)


def _lab(store: Store) -> tuple[int, int, list[int]]:
    """T-A loaded with three 60-minute jobs, T-B idle; capacities set."""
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


def test_balance_report_tiers(store: Store) -> None:
    _lab(store)
    report = balance_report(store, as_of="2026-12-19")
    assert [row.technician_code for row in report] == ["T-A", "T-B"]
    loaded, idle = report
    assert (loaded.open_jobs, loaded.estimated_minutes) == (3, 180)
    assert loaded.backlog_weeks == Decimal("1.5")
    assert loaded.tier == "loaded"
    assert (idle.open_jobs, idle.tier) == (0, "idle")


def test_rebalance_suggestions_before_after(store: Store) -> None:
    _lab(store)
    suggestions = rebalance_suggestions(store, as_of="2026-12-19")
    assert len(suggestions) == 1
    move = suggestions[0]
    assert (move.job_code, move.from_technician, move.to_technician) == ("JOB-2", "T-A", "T-B")
    assert move.estimated_minutes == 60
    assert move.source_backlog_weeks_before == Decimal("1.5")
    assert move.source_backlog_weeks_after == Decimal(1)
    assert move.target_backlog_weeks_before == Decimal(0)
    assert move.target_backlog_weeks_after == Decimal("0.025")


def test_apply_rebalance_records_and_audits(store: Store) -> None:
    loaded_id, idle_id, job_ids = _lab(store)
    move = apply_rebalance(
        store,
        actor=ACTOR,
        job_id=job_ids[2],
        to_technician_id=idle_id,
        moved_on="2026-12-19",
        reason="level the queues",
    )
    assert move.from_technician_id == loaded_id
    assert move.to_technician_id == idle_id
    assert (move.source_backlog_minutes, move.target_backlog_minutes) == (180, 0)
    assert move.override_guard is False
    assert get_job(store, job_ids[2]).technician_id == idle_id
    assert [row.id for row in list_rebalance_moves(store)] == [move.id]
    audit = store.list_audit(entity_type="job", entity_id=job_ids[2], action="job.rebalance")
    assert len(audit) == 1
    assert "T-A -> T-B" in audit[0].detail


def test_apply_rebalance_guards(store: Store) -> None:
    loaded_id, idle_id, job_ids = _lab(store)
    with pytest.raises(ConflictError, match="already sits"):
        apply_rebalance(
            store,
            actor=ACTOR,
            job_id=job_ids[0],
            to_technician_id=loaded_id,
            moved_on="2026-12-19",
            reason="same bench",
        )
    transition_job(store, actor=ACTOR, job_id=job_ids[0], target=JobStatus.SCHEDULED)
    transition_job(store, actor=ACTOR, job_id=job_ids[0], target=JobStatus.IN_PROGRESS)
    with pytest.raises(ConflictError, match="in_progress"):
        apply_rebalance(
            store,
            actor=ACTOR,
            job_id=job_ids[0],
            to_technician_id=idle_id,
            moved_on="2026-12-19",
            reason="on the bench",
        )
    set_technician_active(store, actor=ACTOR, technician_id=idle_id, active=False)
    with pytest.raises(ConflictError, match="inactive"):
        apply_rebalance(
            store,
            actor=ACTOR,
            job_id=job_ids[1],
            to_technician_id=idle_id,
            moved_on="2026-12-19",
            reason="away",
        )
