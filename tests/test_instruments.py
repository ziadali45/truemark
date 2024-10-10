from datetime import date

import pytest

from helpers import ACTOR, make_customer, make_instrument, make_store
from truemark.customers import set_customer_active
from truemark.errors import ConflictError, NotFoundError, ValidationError
from truemark.instruments import (
    compute_next_due,
    list_instruments,
    record_calibration,
    retire_instrument,
)
from truemark.specs import InstrumentStatus


def test_due_date_derived_from_interval() -> None:
    assert compute_next_due(date(2026, 1, 31), 1) == date(2026, 2, 28)
    assert compute_next_due(None, 12) is None
    store = make_store()
    customer = make_customer(store)
    instrument = make_instrument(store, customer.id)
    assert instrument.next_due_on == date(2027, 1, 31)


def test_duplicate_code_or_serial_per_customer() -> None:
    store = make_store()
    customer = make_customer(store)
    other = make_customer(store, "BETA")
    make_instrument(store, customer.id)
    with pytest.raises(ConflictError):
        make_instrument(store, customer.id)
    # Same code under a different customer is a different instrument.
    assert make_instrument(store, other.id) is not None


def test_inactive_customer_and_unknown_customer() -> None:
    store = make_store()
    customer = make_customer(store)
    set_customer_active(store, actor=ACTOR, customer_id=customer.id, active=False)
    with pytest.raises(ConflictError, match="inactive"):
        make_instrument(store, customer.id)
    with pytest.raises(NotFoundError):
        make_instrument(store, 999)


def test_record_calibration_advances_due_and_refuses_backwards() -> None:
    store = make_store()
    customer = make_customer(store)
    instrument = make_instrument(store, customer.id)
    updated = record_calibration(
        store, actor=ACTOR, instrument_id=instrument.id, calibrated_on=date(2027, 2, 15)
    )
    assert updated.last_calibrated_on == date(2027, 2, 15)
    assert updated.next_due_on == date(2028, 2, 15)
    with pytest.raises(ValidationError, match="before previous"):
        record_calibration(
            store, actor=ACTOR, instrument_id=instrument.id, calibrated_on=date(2027, 1, 1)
        )


def test_retire_excludes_from_default_list() -> None:
    store = make_store()
    customer = make_customer(store)
    instrument = make_instrument(store, customer.id)
    retired = retire_instrument(store, actor=ACTOR, instrument_id=instrument.id)
    assert retired.status is InstrumentStatus.RETIRED
    assert list_instruments(store) == []
    assert len(list_instruments(store, include_retired=True)) == 1
    with pytest.raises(ConflictError):
        record_calibration(
            store, actor=ACTOR, instrument_id=instrument.id, calibrated_on=date(2027, 1, 1)
        )
