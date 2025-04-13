"""Multi-currency rates and conversion."""

from decimal import Decimal

import pytest

from helpers import ACTOR, make_completed_job
from truemark.billing import create_invoice, transition_invoice
from truemark.currency import (
    convert_cents,
    list_rates,
    outstanding_by_currency,
    rate_on,
    set_rate,
)
from truemark.errors import BlockedError, ValidationError
from truemark.specs import InvoiceStatus
from truemark.store import Store


def test_rate_recording_and_conversion(store: Store) -> None:
    recorded = set_rate(
        store,
        actor=ACTOR,
        from_currency="usd",
        to_currency="EGP",
        rate="48.50",
        effective_on="2026-12-01",
    )
    assert recorded.from_currency == "USD"
    assert recorded.rate == "48.5"
    assert rate_on(store, from_currency="USD", to_currency="EGP", on="2026-12-15") == Decimal(
        "48.5"
    )
    assert (
        convert_cents(
            store, amount_cents=10000, from_currency="USD", to_currency="EGP", on="2026-12-15"
        )
        == 485000
    )
    inverse = rate_on(store, from_currency="EGP", to_currency="USD", on="2026-12-15")
    assert inverse == Decimal(1) / Decimal("48.5")
    assert (
        convert_cents(
            store, amount_cents=485000, from_currency="EGP", to_currency="USD", on="2026-12-15"
        )
        == 10000
    )
    assert rate_on(store, from_currency="EGP", to_currency="EGP", on="2026-12-15") == Decimal(1)
    assert [rate.id for rate in list_rates(store)] == [recorded.id]


def test_rate_validation_and_missing_rate(store: Store) -> None:
    with pytest.raises(ValidationError, match="three-letter"):
        set_rate(
            store,
            actor=ACTOR,
            from_currency="US",
            to_currency="EGP",
            rate="1",
            effective_on="2026-12-01",
        )
    with pytest.raises(ValidationError, match="must differ"):
        set_rate(
            store,
            actor=ACTOR,
            from_currency="EGP",
            to_currency="EGP",
            rate="1",
            effective_on="2026-12-01",
        )
    with pytest.raises(ValidationError, match="positive"):
        set_rate(
            store,
            actor=ACTOR,
            from_currency="USD",
            to_currency="EGP",
            rate="0",
            effective_on="2026-12-01",
        )
    set_rate(
        store,
        actor=ACTOR,
        from_currency="USD",
        to_currency="EGP",
        rate="48",
        effective_on="2026-12-01",
    )
    with pytest.raises(BlockedError, match="already recorded"):
        set_rate(
            store,
            actor=ACTOR,
            from_currency="USD",
            to_currency="EGP",
            rate="49",
            effective_on="2026-12-01",
        )
    with pytest.raises(BlockedError, match="no EUR->EGP"):
        rate_on(store, from_currency="EUR", to_currency="EGP", on="2026-12-15")
    assert outstanding_by_currency(store, base_currency="EGP", as_of="2026-12-15") == []


def test_invoice_currency_writer_and_outstanding(store: Store) -> None:
    job = make_completed_job(store)
    row = store.query_one(
        "SELECT i.customer_id AS cid FROM calibration_jobs j"
        " JOIN instruments i ON i.id = j.instrument_id WHERE j.id = ?",
        (job.id,),
    )
    assert row is not None
    invoice = create_invoice(
        store,
        actor=ACTOR,
        customer_id=int(row["cid"]),
        number="INV-USD-1",
        job_ids=[job.id],
        currency="usd",
    )
    assert invoice.currency == "USD"
    transition_invoice(
        store, actor=ACTOR, invoice_id=invoice.id, target=InvoiceStatus.ISSUED, on="2026-12-12"
    )
    set_rate(
        store,
        actor=ACTOR,
        from_currency="USD",
        to_currency="EGP",
        rate="48",
        effective_on="2026-12-01",
    )
    report = outstanding_by_currency(store, base_currency="EGP", as_of="2026-12-15")
    assert len(report) == 1
    assert report[0]["currency"] == "USD"
    assert report[0]["total_cents"] == job.price_cents
    assert report[0]["converted_cents"] == job.price_cents * 48
    with pytest.raises(ValidationError, match="currency"):
        create_invoice(
            store,
            actor=ACTOR,
            customer_id=int(row["cid"]),
            number="INV-BAD",
            job_ids=[job.id],
            currency="dollars",
        )
