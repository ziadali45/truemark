"""Customer SLA breach forecasting: basis, projections, snapshots."""

from datetime import date, timedelta

from helpers import (
    ACTOR,
    complete_job,
    make_customer,
    make_instrument,
    make_standard,
    make_technician,
)
from truemark.jobs import create_job
from truemark.sla_forecast import customer_risk, job_projections, turnaround_basis
from truemark.store import Store


def _open_job(store: Store, instrument_id: int, code: str, received: str, promised: str | None):
    return create_job(
        store,
        actor=ACTOR,
        code=code,
        instrument_id=instrument_id,
        received_on=received,
        promised_on=promised,
    )


def _history_lab(store: Store) -> int:
    """ACME with turnarounds 4, 6, 8, 20 days; returns instrument id."""
    customer = make_customer(store)
    instrument = make_instrument(store, customer.id)
    technician = make_technician(store)
    standard = make_standard(store)
    for index, days in enumerate((4, 6, 8, 20)):
        job = create_job(
            store,
            actor=ACTOR,
            code=f"HIST-{index}",
            instrument_id=instrument.id,
            received_on="2026-11-01",
            technician_id=technician.id,
            standard_id=standard.id,
            promised_on="2026-11-15",
        )
        complete_job(store, job.id, on=date(2026, 11, 1) + timedelta(days=days))
    return instrument.id


def test_turnaround_basis_customer_lab_and_default(store: Store) -> None:
    empty = turnaround_basis(store, customer_code="ACME", as_of="2026-12-23")
    assert (empty.basis, empty.median_days, empty.p90_days) == ("default", 10, 15)
    _history_lab(store)
    own = turnaround_basis(store, customer_code="ACME", as_of="2026-12-23")
    assert own.basis == "customer"
    assert own.completed_jobs == 4
    assert own.median_days == 6
    assert own.p90_days == 20
    other = turnaround_basis(store, customer_code="NEWCO", as_of="2026-12-23")
    assert (other.basis, other.completed_jobs, other.median_days) == ("lab", 4, 6)


def test_job_projections_rank_risk_tiers(store: Store) -> None:
    instrument_id = _history_lab(store)
    _open_job(store, instrument_id, "JOB-A", "2026-12-20", "2026-12-24")
    _open_job(store, instrument_id, "JOB-B", "2026-12-21", "2027-01-20")
    _open_job(store, instrument_id, "JOB-C", "2026-12-22", None)
    projections = job_projections(store, as_of="2026-12-23")
    assert [item.job_code for item in projections] == ["JOB-A", "JOB-B", "JOB-C"]
    first = projections[0]
    assert first.risk == "critical"
    assert first.queue_position == 1
    assert first.expected_days == 6
    assert first.projected_on == date(2026, 12, 26)
    assert first.projected_p90_on == date(2027, 1, 9)
    assert first.projected_late_days == 2
    assert projections[1].risk == "comfortable"
    assert projections[1].projected_on == date(2026, 12, 27)
    assert projections[2].risk == "unpromised"
    assert projections[2].projected_late_days == 0


def test_projection_watch_and_breached_tiers(store: Store) -> None:
    instrument_id = _history_lab(store)
    _open_job(store, instrument_id, "JOB-W", "2026-12-20", "2026-12-27")
    watch = job_projections(store, as_of="2026-12-23")[0]
    assert watch.risk == "watch"  # median lands 12-26, p90 misses
    breached = job_projections(store, as_of="2026-12-28")[0]
    assert breached.risk == "breached"


def test_customer_risk_rollup(store: Store) -> None:
    instrument_id = _history_lab(store)
    _open_job(store, instrument_id, "JOB-A", "2026-12-20", "2026-12-24")
    _open_job(store, instrument_id, "JOB-B", "2026-12-21", "2027-01-20")
    rollup = customer_risk(store, as_of="2026-12-23")
    assert len(rollup) == 1
    row = rollup[0]
    assert row.customer_code == "ACME"
    assert (row.open_jobs, row.critical_jobs, row.watch_jobs) == (2, 1, 0)
    assert row.worst_risk == "critical"
    assert row.earliest_promised_on == date(2026, 12, 24)
    assert row.max_projected_late_days == 2
