"""Weibull fit against synthetic wear-out and random-failure samples."""

import math

import pytest

from truemark.errors import ValidationError
from truemark.weibull import b_life, failure_probability, fit_weibull, hazard_rate


def test_wear_out_sample_recovers_shape() -> None:
    # Quantiles of Weibull(beta=2.5, eta=1000) at median ranks.
    times = [1000.0 * (-math.log(1.0 - (i - 0.3) / 10.4)) ** 0.4 for i in range(1, 11)]
    fit = fit_weibull(times)
    assert fit.sample_size == 10
    assert fit.beta == pytest.approx(2.5, rel=0.02)
    assert fit.eta == pytest.approx(1000.0, rel=0.02)
    assert fit.r_squared > 0.99


def test_probability_and_b_life_are_inverse() -> None:
    fit = fit_weibull([120.0, 340.0, 560.0, 890.0, 1400.0, 2100.0])
    assert failure_probability(fit, 0.0) == 0.0
    median = b_life(fit, 0.5)
    assert failure_probability(fit, median) == pytest.approx(0.5, abs=1e-9)
    assert b_life(fit, 0.1) < median < b_life(fit, 0.9)
    assert hazard_rate(fit, median) > 0


def test_refuses_degenerate_samples() -> None:
    with pytest.raises(ValidationError, match="at least three"):
        fit_weibull([10.0, 20.0])
    with pytest.raises(ValidationError, match="positive"):
        fit_weibull([10.0, 0.0, 30.0])
    with pytest.raises(ValidationError, match="identical"):
        fit_weibull([10.0, 10.0, 10.0])
    fit = fit_weibull([10.0, 30.0, 90.0])
    with pytest.raises(ValidationError, match="fraction"):
        b_life(fit, 1.0)
    with pytest.raises(ValidationError, match="negative"):
        failure_probability(fit, -1.0)
    with pytest.raises(ValidationError, match="positive"):
        hazard_rate(fit, 0.0)
