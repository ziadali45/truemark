"""Shipping label data and ready-to-ship derivation."""

import pytest

from helpers import ACTOR, make_completed_job, make_customer, make_instrument
from truemark import custody, custody_dispatch, shipping
from truemark.customers import create_customer
from truemark.errors import ValidationError
from truemark.store import Store


def test_label_uses_customer_address(store: Store) -> None:
    customer = create_customer(
        store,
        actor=ACTOR,
        code="SHIPCO",
        name="Ship Co",
        email="ship@example.com",
        address="12 Dock Road, Springfield",
    )
    instrument = make_instrument(store, customer.id)
    label = shipping.label_for_instrument(store, instrument.id)
    assert label.address == "12 Dock Road, Springfield"
    assert label.serial == instrument.serial
    assert label.job_code == ""
    csv_text = shipping.labels_csv([label])
    assert csv_text.splitlines()[0].startswith("customer_code,customer_name,address")
    assert "12 Dock Road, Springfield" in csv_text


def test_label_job_must_match(store: Store) -> None:
    job = make_completed_job(store)
    other = make_instrument(store, make_customer(store, code="OTHER").id, code="INST-9")
    with pytest.raises(ValidationError, match="different instrument"):
        shipping.label_for_instrument(store, other.id, job_id=job.id)
    label = shipping.label_for_instrument(store, job.instrument_id, job_id=job.id)
    assert label.job_code == job.code
    assert job.code in label.contents


def test_ready_to_ship_tracks_custody(store: Store) -> None:
    job = make_completed_job(store)
    assert shipping.ready_to_ship(store, as_of="2026-12-20") == []
    custody.check_in(
        store,
        actor=ACTOR,
        instrument_id=job.instrument_id,
        occurred_on="2026-12-10",
        job_id=job.id,
    )
    ready = shipping.ready_to_ship(store, as_of="2026-12-20")
    assert [label.job_code for label in ready] == [job.code]
    custody_dispatch.check_out(
        store, actor=ACTOR, instrument_id=job.instrument_id, occurred_on="2026-12-16"
    )
    assert shipping.ready_to_ship(store, as_of="2026-12-20") == []
