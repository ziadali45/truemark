"""Accreditation readiness: expiry horizon and coverage gaps."""

from decimal import Decimal

import pytest

from helpers import ACTOR
from truemark.accreditation import create_scope
from truemark.accreditation_readiness import coverage_gaps, expiry_horizon
from truemark.errors import ValidationError
from truemark.store import Store


def add_scope(
    store: Store,
    code: str,
    *,
    low: str = "0",
    high: str = "300",
    valid_to: str | None = "2028-12-31",
    parameter: str = "length",
    unit: str = "mm",
) -> int:
    scope = create_scope(
        store,
        actor=ACTOR,
        code=code,
        parameter=parameter,
        range_low=low,
        range_high=high,
        unit=unit,
        cmc_value="0.01",
        valid_from="2026-01-01",
        valid_to=valid_to,
    )
    return scope.id


def test_expiry_horizon_orders_soonest_first_and_buckets(store: Store) -> None:
    add_scope(store, "SCOPE-FAR", valid_to="2029-06-30")
    add_scope(store, "SCOPE-SOON", low="300", high="600", valid_to="2027-02-15")
    add_scope(store, "SCOPE-OPEN", low="600", high="900", valid_to=None)
    rows = expiry_horizon(store, as_of="2026-12-26")
    assert [row.scope_code for row in rows] == ["SCOPE-SOON", "SCOPE-FAR", "SCOPE-OPEN"]
    assert rows[0].bucket == "within-90-days"
    assert rows[0].days_left == 51
    assert rows[1].bucket == "beyond-a-year"
    assert rows[2].bucket == "open-ended"
    assert rows[2].days_left is None


def test_expiry_horizon_window_keeps_expired_and_drops_open_ended(store: Store) -> None:
    add_scope(store, "SCOPE-LAPSED", valid_to="2026-11-30")
    add_scope(store, "SCOPE-OPEN", low="300", high="600", valid_to=None)
    add_scope(store, "SCOPE-FAR", low="600", high="900", valid_to="2029-06-30")
    rows = expiry_horizon(store, as_of="2026-12-26", within_days=180)
    assert [row.scope_code for row in rows] == ["SCOPE-LAPSED"]
    assert rows[0].bucket == "expired"
    assert rows[0].days_left == -26


@pytest.mark.parametrize("within", [-1, 3651])
def test_expiry_horizon_refuses_an_absurd_window(store: Store, within: int) -> None:
    with pytest.raises(ValidationError, match="within_days"):
        expiry_horizon(store, as_of="2026-12-26", within_days=within)


def test_coverage_gaps_finds_the_hole_between_scopes(store: Store) -> None:
    add_scope(store, "SCOPE-LOW", low="0", high="300")
    add_scope(store, "SCOPE-HIGH", low="500", high="900")
    gaps = coverage_gaps(
        store, parameter="length", unit="mm", range_low="0", range_high="1000", as_of="2026-12-26"
    )
    assert [(gap.gap_low, gap.gap_high) for gap in gaps] == [
        (Decimal("300"), Decimal("500")),
        (Decimal("900"), Decimal("1000")),
    ]
    assert gaps[0].width == Decimal("200")


def test_coverage_gaps_touching_ranges_leave_no_hole(store: Store) -> None:
    add_scope(store, "SCOPE-LOW", low="0", high="300")
    add_scope(store, "SCOPE-HIGH", low="300", high="600")
    gaps = coverage_gaps(
        store, parameter="length", unit="mm", range_low="100", range_high="500", as_of="2026-12-26"
    )
    assert gaps == []


def test_coverage_gaps_ignores_other_units_and_expired_scopes(store: Store) -> None:
    add_scope(store, "SCOPE-INCH", low="0", high="12", unit="in")
    add_scope(store, "SCOPE-LAPSED", low="0", high="300", valid_to="2026-06-30")
    gaps = coverage_gaps(
        store, parameter="length", unit="mm", range_low="0", range_high="300", as_of="2026-12-26"
    )
    assert len(gaps) == 1
    assert gaps[0].width == Decimal("300")


def test_coverage_gaps_refuses_an_inverted_interval(store: Store) -> None:
    with pytest.raises(ValidationError, match="must exceed"):
        coverage_gaps(
            store,
            parameter="length",
            unit="mm",
            range_low="300",
            range_high="0",
            as_of="2026-12-26",
        )
