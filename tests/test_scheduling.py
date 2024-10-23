from datetime import date

import pytest

from helpers import ACTOR, make_customer, make_instrument, make_job
from truemark.errors import ValidationError
from truemark.instruments import create_instrument
from truemark.jobs import transition_job
from truemark.scheduling import due_instruments, never_calibrated, promised_risk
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
