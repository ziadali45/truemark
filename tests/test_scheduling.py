from datetime import date

import pytest

from helpers import ACTOR, make_customer, make_instrument, make_job, make_technician
from truemark.errors import ValidationError
from truemark.instruments import create_instrument
from truemark.jobs import create_job
from truemark.jobs_lifecycle import transition_job
from truemark.scheduling import (
    due_instruments,
    expiring_standard_impact,
    never_calibrated,
    overdue_escalations,
    promised_risk,
    technician_workload,
)
from truemark.specs import JobStatus
from truemark.store import Store


def test_due_window_and_overdue_flag(store: Store) -> None:
    customer = make_customer(store)
    make_instrument(store, customer.id)  # last 2026-01-31, due 2027-01-31
    create_instrument(
        store,
        actor=ACTOR,
        customer_id=customer.id,
        code="NEW-1",
        description="Pressure gauge",
        serial="PG-1",
        interval_months=6,
    )
    due = due_instruments(store, as_of=date(2027, 1, 15), within_days=30)
    assert len(due) == 1
    assert due[0].code == "CAL-1"
    assert due[0].days_until_due == 16
    assert due[0].overdue is False
    overdue = due_instruments(store, as_of=date(2027, 2, 10), within_days=0)
    assert overdue[0].overdue is True
    assert overdue[0].days_until_due == -10
    assert due_instruments(store, as_of=date(2026, 6, 1), within_days=30) == []
    assert len(never_calibrated(store)) == 1
    with pytest.raises(ValidationError):
        due_instruments(store, as_of=date(2027, 1, 1), within_days=-1)


def test_promised_risk_orders_overdue_first(store: Store) -> None:
    late = make_job(store, code="JOB-LATE")  # promised 2026-12-15
    soon = make_job(store, code="JOB-SOON")
    transition_job(store, actor=ACTOR, job_id=soon.id, target=JobStatus.CANCELLED)
    risk = promised_risk(store, as_of=date(2026, 12, 20), within_days=7)
    assert [item.code for item in risk] == ["JOB-LATE"]
    assert risk[0].job_id == late.id
    assert risk[0].days_until_promised == -5
    assert risk[0].overdue is True
    assert risk[0].customer_code == "CUST-JOB-LATE"
    assert risk[0].technician_code == "TECH-JOB-LATE"
    early = promised_risk(store, as_of=date(2026, 12, 1), within_days=7)
    assert early == []
    with pytest.raises(ValidationError):
        promised_risk(store, as_of=date(2026, 12, 1), within_days=-1)


def test_technician_workload_counts(store: Store) -> None:
    busy = make_job(store, code="JOB-1")  # promised 2026-12-15, tech TECH-JOB-1
    customer = make_customer(store, "OTHER")
    instrument = make_instrument(store, customer.id, code="CAL-9")
    create_job(
        store,
        actor=ACTOR,
        code="JOB-2",
        instrument_id=instrument.id,
        received_on="2026-12-02",
        technician_id=busy.technician_id,
    )
    make_technician(store, code="T-IDLE")
    load = technician_workload(store, as_of=date(2026, 12, 20))
    assert [(item.code, item.open_jobs) for item in load] == [
        ("TECH-JOB-1", 2),
        ("T-IDLE", 0),
    ]
    assert load[0].overdue_jobs == 1
    assert load[0].unpromised_jobs == 1
    assert load[0].next_promised_on == date(2026, 12, 15)
    assert load[1].next_promised_on is None


def test_expiring_standard_impact(store: Store) -> None:
    make_job(store, code="JOB-1")  # standard STD-JOB-1 expires 2027-06-30
    far = expiring_standard_impact(store, as_of=date(2026, 12, 20), within_days=30)
    assert far == []
    near = expiring_standard_impact(store, as_of=date(2027, 6, 1), within_days=30)
    assert len(near) == 1
    assert near[0].code == "STD-JOB-1"
    assert near[0].days_until_expiry == 29
    assert near[0].expired is False
    assert near[0].open_jobs == 1
    assert near[0].earliest_promised_on == date(2026, 12, 15)
    after = expiring_standard_impact(store, as_of=date(2027, 7, 10), within_days=0)
    assert after[0].expired is True
    assert after[0].days_until_expiry == -10
    with pytest.raises(ValidationError):
        expiring_standard_impact(store, as_of=date(2027, 1, 1), within_days=-1)


def test_overdue_escalation_levels(store: Store) -> None:
    make_job(store, code="JOB-1")  # promised 2026-12-15
    assert overdue_escalations(store, as_of=date(2026, 12, 15)) == []
    warning = overdue_escalations(store, as_of=date(2026, 12, 20))
    assert [(item.code, item.days_overdue, item.level) for item in warning] == [
        ("JOB-1", 5, "warning")
    ]
    escalated = overdue_escalations(store, as_of=date(2026, 12, 30))
    assert escalated[0].level == "escalated"
    critical = overdue_escalations(store, as_of=date(2027, 2, 1))
    assert critical[0].days_overdue == 48
    assert critical[0].level == "critical"
    assert critical[0].customer_code == "CUST-JOB-1"
