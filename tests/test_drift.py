"""Measurement drift analysis."""

from datetime import date
from decimal import Decimal

from helpers import (
    ACTOR,
    make_customer,
    make_instrument,
    make_point,
    make_standard,
    make_technician,
)
from truemark.drift import point_history
from truemark.drift_watchlist import drift_watchlist, instrument_drift
from truemark.jobs import create_job
from truemark.jobs_lifecycle import transition_job
from truemark.measurements import record_reading
from truemark.specs import JobStatus
from truemark.store import Store


def completed_job(
    store: Store,
    instrument_id: int,
    technician_id: int,
    standard_id: int,
    code: str,
    received: str,
    completed: date,
    as_found: str,
) -> None:
    job = create_job(
        store,
        actor=ACTOR,
        code=code,
        instrument_id=instrument_id,
        received_on=received,
        technician_id=technician_id,
        standard_id=standard_id,
    )
    point = make_point(store, job.id)
    record_reading(store, actor=ACTOR, point_id=point.id, phase="as_found", value=as_found)
    record_reading(store, actor=ACTOR, point_id=point.id, phase="as_left", value="10.0")
    for target in (JobStatus.SCHEDULED, JobStatus.IN_PROGRESS, JobStatus.AWAITING_REVIEW):
        transition_job(store, actor=ACTOR, job_id=job.id, target=target)
    transition_job(store, actor=ACTOR, job_id=job.id, target=JobStatus.COMPLETED, on=completed)


def test_drift_summary_and_watchlist(store: Store) -> None:
    customer = make_customer(store)
    instrument = make_instrument(store, customer.id)
    technician = make_technician(store)
    standard = make_standard(store)
    completed_job(
        store,
        instrument.id,
        technician.id,
        standard.id,
        "JOB-1",
        "2026-07-05",
        date(2026, 7, 10),
        "10.1",
    )
    completed_job(
        store,
        instrument.id,
        technician.id,
        standard.id,
        "JOB-2",
        "2027-01-05",
        date(2027, 1, 10),
        "10.4",
    )
    history = point_history(store, instrument.id)
    assert [reading.as_found_deviation for reading in history] == [
        Decimal("0.1"),
        Decimal("0.4"),
    ]
    summaries = instrument_drift(store, instrument.id)
    assert len(summaries) == 1
    summary = summaries[0]
    assert summary.readings == 2
    assert summary.drift_per_month is not None
    assert summary.drift_per_month > Decimal("0.04")
    assert summary.months_to_breach is not None
    assert Decimal(1) < summary.months_to_breach < Decimal(3)
    watchlist = drift_watchlist(store)
    assert [entry.instrument_code for entry in watchlist] == [instrument.code]
