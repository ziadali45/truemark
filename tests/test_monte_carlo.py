"""Seeded Monte Carlo uncertainty propagation."""

from decimal import Decimal

import pytest

from truemark.errors import ValidationError
from truemark.monte_carlo import analytic_combined, propagate_normal


def test_seeded_result_is_reproducible_and_sane() -> None:
    components = [Decimal("0.03"), Decimal("0.04")]
    first = propagate_normal(estimate=Decimal("10"), components=components, trials=5000)
    second = propagate_normal(estimate=Decimal("10"), components=components, trials=5000)
    assert first == second
    assert abs(first.mean - Decimal("10")) < Decimal("0.01")
    assert abs(first.standard_deviation - Decimal("0.05")) < Decimal("0.01")
    assert first.coverage_low < Decimal("10") < first.coverage_high
    assert analytic_combined(components) == Decimal("0.05")


def test_monte_carlo_validation() -> None:
    with pytest.raises(ValidationError, match="at least 1000"):
        propagate_normal(estimate=Decimal(0), components=[Decimal(1)], trials=10)
    with pytest.raises(ValidationError, match="at least one component"):
        propagate_normal(estimate=Decimal(0), components=[])
    with pytest.raises(ValidationError, match="must not be negative"):
        propagate_normal(estimate=Decimal(0), components=[Decimal("-1")])
