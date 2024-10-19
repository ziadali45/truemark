from datetime import date

import pytest

from helpers import ACTOR, make_customer, make_instrument
from truemark.errors import ValidationError
from truemark.instruments import create_instrument
from truemark.scheduling import due_instruments, never_calibrated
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
