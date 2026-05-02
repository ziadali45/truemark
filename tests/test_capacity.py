"""Capacity planning."""

from datetime import date

from helpers import ACTOR, make_customer, make_instrument, make_technician
from truemark.capacity import (
    capacity_report,
    job_estimate_minutes,
    set_weekly_capacity,
    suggest_assignment,
    technician_load,
    week_bounds,
)
from truemark.jobs import assign_job, create_job
from truemark.specs import CalibrationJob
from truemark.store import Store


def test_load_and_suggestion(store: Store, job: CalibrationJob) -> None:
    technician = make_technician(store, code="T99")
    set_weekly_capacity(
        store, actor=ACTOR, technician_id=technician.id, weekly_capacity_minutes=600
    )
    assign_job(store, actor=ACTOR, job_id=job.id, technician_id=technician.id)
    assert job_estimate_minutes(store, job.id) == 30
    load = technician_load(store, technician.id, week_of="2026-12-15")
    assert load.booked_minutes == 30
    assert load.headroom_minutes == 570
    assert load.open_jobs == 1
    report = capacity_report(store, week_of="2026-12-15")
    assert report[0].technician_code == "T99"
    customer = make_customer(store, code="CUST-X")
    instrument = make_instrument(store, customer.id, code="INST-X")
    unassigned = create_job(
        store,
        actor=ACTOR,
        code="JOB-X",
        instrument_id=instrument.id,
        received_on="2026-12-01",
    )
    suggestions = suggest_assignment(store, unassigned.id, week_of="2026-12-01")
    assert suggestions
    assert all(entry.competent for entry in suggestions)


def test_week_bounds() -> None:
    monday, sunday = week_bounds(date(2026, 12, 2))
    assert monday == date(2026, 11, 30)
    assert sunday == date(2026, 12, 6)
