"""Exact Decimal drift regression."""

from decimal import Decimal

import pytest

from truemark.errors import ValidationError
from truemark.regression import crossing_day, fit_drift, predict, prediction_interval_half_width


def test_perfect_line_fit() -> None:
    days = [Decimal(d) for d in (0, 30, 60, 90)]
    deviations = [Decimal(v) for v in ("0.10", "0.16", "0.22", "0.28")]
    fit = fit_drift(days, deviations)
    assert fit.slope_per_day == Decimal("0.002")
    assert fit.intercept == Decimal("0.10")
    assert fit.max_residual == 0
    assert fit.r_squared == 1
    assert predict(fit, Decimal(120)) == Decimal("0.34")
    assert crossing_day(fit, Decimal("0.50")) == Decimal(200)
    assert prediction_interval_half_width(fit, days, Decimal(120)) == 0


def test_fit_validation_and_flat_line() -> None:
    with pytest.raises(ValidationError, match="same length"):
        fit_drift([Decimal(0)], [Decimal(1), Decimal(2)])
    with pytest.raises(ValidationError, match="at least 3"):
        fit_drift([Decimal(0), Decimal(1)], [Decimal(1), Decimal(1)])
    flat = fit_drift(
        [Decimal(d) for d in (0, 10, 20)],
        [Decimal("0.5")] * 3,
    )
    assert flat.slope_per_day == 0
    assert crossing_day(flat, Decimal("0.9")) is None
