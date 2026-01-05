"""Optimisation report: backlog weeks, moves, unassigned urgency."""

from decimal import Decimal

import pytest

from helpers import ACTOR, make_customer, make_instrument, make_technician
from truemark.competencies import record_competency
from truemark.errors import ValidationError
from truemark.jobs import create_job
from truemark.scheduling_optimise import optimisation_report
from truemark.store import Store


def _job(
    store: Store,
    code: str,
    *,
    technician_id: int | None,
    promised_on: str | None = "2026-12-20",
    instrument_type: str = "caliper",
) -> None:
    customer = make_customer(store, code=f"C-{code}")
    instrument = make_instrument(
        store, customer.id, code=f"I-{code}", instrument_type=instrument_type
    )
    create_job(
        store,
        actor=ACTOR,
        code=code,
        instrument_id=instrument.id,
        received_on="2026-12-01",
        technician_id=technician_id,
        promised_on=promised_on,
    )


def test_queues_rank_by_backlog_weeks(store: Store) -> None:
    busy = make_technician(store, code="BUSY")
    idle = make_technician(store, code="IDLE")
    for index in range(3):
        _job(store, f"J{index}", technician_id=busy.id)
    report = optimisation_report(store, as_of="2026-12-10")
    assert [queue.technician_code for queue in report.queues] == ["BUSY", "IDLE"]
    assert report.queues[0].open_jobs == 3
    assert report.queues[0].estimated_minutes == 180
    assert report.queues[0].backlog_weeks == Decimal(180) / Decimal(2400)
    assert report.queues[1].backlog_weeks == 0
    assert report.imbalance_weeks == report.queues[0].backlog_weeks
    assert idle.code == "IDLE"


def test_moves_suggest_latest_promised_to_idle_colleague(store: Store) -> None:
    busy = make_technician(store, code="BUSY")
    make_technician(store, code="IDLE")
    _job(store, "EARLY", technician_id=busy.id, promised_on="2026-12-12")
    _job(store, "LATE", technician_id=busy.id, promised_on="2026-12-28")
    _job(store, "MID", technician_id=busy.id, promised_on="2026-12-20")
    report = optimisation_report(store, as_of="2026-12-10")
    assert report.moves
    assert report.moves[0].job_code == "LATE"
    assert report.moves[0].from_technician == "BUSY"
    assert report.moves[0].to_technician == "IDLE"
    assert report.moves[0].backlog_weeks_saved == Decimal(60) / Decimal(2400)
    assert all(move.job_code != "EARLY" or len(report.moves) == 3 for move in report.moves)


def test_no_moves_when_balanced_or_capped_at_zero(store: Store) -> None:
    first = make_technician(store, code="A01")
    second = make_technician(store, code="B01")
    _job(store, "JA", technician_id=first.id)
    _job(store, "JB", technician_id=second.id)
    assert optimisation_report(store, as_of="2026-12-10").moves == ()
    _job(store, "JC", technician_id=first.id)
    _job(store, "JD", technician_id=first.id)
    capped = optimisation_report(store, as_of="2026-12-10", max_moves=0)
    assert capped.moves == ()
    one = optimisation_report(store, as_of="2026-12-10", max_moves=1)
    assert len(one.moves) == 1


def test_move_respects_competency_gate(store: Store) -> None:
    busy = make_technician(store, code="BUSY")
    gated = make_technician(store, code="GATED")
    record_competency(
        store,
        actor=ACTOR,
        technician_id=gated.id,
        instrument_type="micrometer",
        level=3,
        assessed_on="2026-01-01",
        expires_on="2027-01-01",
    )
    for index in range(3):
        _job(store, f"J{index}", technician_id=busy.id)
    report = optimisation_report(store, as_of="2026-12-10")
    assert report.moves == ()


def test_unassigned_sorted_by_urgency_with_suggestion(store: Store) -> None:
    make_technician(store, code="FREE")
    _job(store, "LATER", technician_id=None, promised_on="2026-12-25")
    _job(store, "SOON", technician_id=None, promised_on="2026-12-11")
    _job(store, "NONE", technician_id=None, promised_on=None)
    report = optimisation_report(store, as_of="2026-12-10")
    assert [row.job_code for row in report.unassigned] == ["SOON", "LATER", "NONE"]
    assert report.unassigned[0].days_to_promise == 1
    assert report.unassigned[0].suggested_technician == "FREE"
    assert report.unassigned[-1].days_to_promise is None


def test_overdue_jobs_counted_in_queue(store: Store) -> None:
    tech = make_technician(store, code="LATE")
    _job(store, "OLD", technician_id=tech.id, promised_on="2026-12-05")
    _job(store, "NEW", technician_id=tech.id, promised_on="2026-12-20")
    report = optimisation_report(store, as_of="2026-12-10")
    assert report.queues[0].overdue_jobs == 1


def test_empty_lab_and_bad_arguments(store: Store) -> None:
    report = optimisation_report(store, as_of="2026-12-10")
    assert report.queues == () and report.moves == () and report.unassigned == ()
    assert report.imbalance_weeks == 0
    with pytest.raises(ValidationError, match="max_moves"):
        optimisation_report(store, as_of="2026-12-10", max_moves=-1)
    with pytest.raises(ValidationError):
        optimisation_report(store, as_of="not-a-date")
