"""Weibull reliability for instrument failure and drift intervals.

The two-parameter Weibull distribution models time-to-failure with a
shape parameter beta (beta < 1 infant mortality, beta = 1 random,
beta > 1 wear-out) and characteristic life eta. Fitting uses median-rank
regression on log-log coordinates — transparent, deterministic, and
adequate for the small samples a calibration lab accumulates — rather
than an opaque optimiser. Floats are used here because the transform is
transcendental; inputs and reported quantiles stay in the caller's unit.
"""

import math
from typing import NamedTuple

from truemark.errors import ValidationError


class WeibullFit(NamedTuple):
    sample_size: int
    beta: float
    eta: float
    r_squared: float


def _median_rank(index: int, n: int) -> float:
    """Benard median-rank approximation for the index-th failure (1-based)."""
    return (index - 0.3) / (n + 0.4)


def fit_weibull(times: list[float]) -> WeibullFit:
    """Fit beta/eta by least squares on ln(-ln(1-F)) versus ln(t)."""
    if len(times) < 3:
        raise ValidationError("Weibull fit needs at least three failure times")
    if any(t <= 0 for t in times):
        raise ValidationError("failure times must be positive")
    ordered = sorted(times)
    n = len(ordered)
    xs = [math.log(t) for t in ordered]
    ys = [math.log(-math.log(1.0 - _median_rank(i + 1, n))) for i in range(n)]
    mean_x = sum(xs) / n
    mean_y = sum(ys) / n
    sxx = sum((x - mean_x) ** 2 for x in xs)
    if sxx == 0:
        raise ValidationError("all failure times identical; shape undefined")
    sxy = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys, strict=True))
    beta = sxy / sxx
    intercept = mean_y - beta * mean_x
    eta = math.exp(-intercept / beta)
    ss_tot = sum((y - mean_y) ** 2 for y in ys)
    ss_res = sum((y - (beta * x + intercept)) ** 2 for x, y in zip(xs, ys, strict=True))
    r_squared = 1.0 - ss_res / ss_tot if ss_tot else 0.0
    return WeibullFit(sample_size=n, beta=beta, eta=eta, r_squared=r_squared)


def failure_probability(fit: WeibullFit, t: float) -> float:
    """F(t): probability of failure by time t under the fitted model."""
    if t < 0:
        raise ValidationError("t must not be negative")
    if t == 0:
        return 0.0
    return float(1.0 - math.exp(-((t / fit.eta) ** fit.beta)))


def b_life(fit: WeibullFit, fraction: float) -> float:
    """Time by which ``fraction`` of units are expected to have failed."""
    if not 0.0 < fraction < 1.0:
        raise ValidationError("fraction must be between 0 and 1 exclusive")
    return float(fit.eta * (-math.log(1.0 - fraction)) ** (1.0 / fit.beta))


def hazard_rate(fit: WeibullFit, t: float) -> float:
    """Instantaneous failure rate at time t."""
    if t <= 0:
        raise ValidationError("t must be positive")
    return float((fit.beta / fit.eta) * (t / fit.eta) ** (fit.beta - 1.0))
