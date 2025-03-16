"""Multi-currency rates and conversion."""

from decimal import Decimal

import pytest

from helpers import ACTOR
from truemark.currency import (
    convert_cents,
    list_rates,
    outstanding_by_currency,
    rate_on,
    set_rate,
)
from truemark.errors import BlockedError, ValidationError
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
