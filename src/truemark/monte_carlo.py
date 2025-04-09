"""Monte Carlo propagation of uncertainty (GUM Supplement 1 style).

Analytic propagation assumes linearity; Monte Carlo sampling
does not. A seeded generator keeps results reproducible: the
same seed, inputs and trial count always give the same
coverage interval, which matters when a certificate is
challenged months later.
"""

import random
from decimal import Decimal, localcontext
from typing import NamedTuple

from truemark.errors import ValidationError


class MonteCarloResult(NamedTuple):
    trials: int
    mean: Decimal
    standard_deviation: Decimal
    coverage_low: Decimal
    coverage_high: Decimal
    coverage_probability: Decimal


def _quantile(sorted_values: list[Decimal], probability: Decimal) -> Decimal:
    if not sorted_values:
        raise ValidationError("quantile needs at least one value")
    position = probability * Decimal(len(sorted_values) - 1)
    lower = int(position)
    fraction = position - Decimal(lower)
    if lower + 1 >= len(sorted_values):
        return sorted_values[-1]
    return sorted_values[lower] + fraction * (sorted_values[lower + 1] - sorted_values[lower])


def propagate_normal(
    *,
    estimate: Decimal,
    components: list[Decimal],
    trials: int = 20000,
    seed: int = 20261225,
    coverage: Decimal = Decimal("0.95"),
) -> MonteCarloResult:
    """Sample the sum of normal components around an estimate.

    ``components`` are standard uncertainties; each trial draws
    one normal deviate per component using a seeded generator.
    """
    if trials < 1000:
        raise ValidationError("Monte Carlo needs at least 1000 trials")
    if not components:
        raise ValidationError("Monte Carlo needs at least one component")
    if any(component < 0 for component in components):
        raise ValidationError("standard uncertainties must not be negative")
    if not Decimal(0) < coverage < Decimal(1):
        raise ValidationError("coverage probability must be between 0 and 1")
    generator = random.Random(seed)
    sigmas = [float(component) for component in components]
    samples: list[Decimal] = []
    for _ in range(trials):
        total = float(estimate)
        for sigma in sigmas:
            total += generator.gauss(0.0, sigma)
        samples.append(Decimal(str(total)))
    samples.sort()
    mean = sum(samples, Decimal(0)) / Decimal(trials)
    with localcontext() as context:
        context.prec = 40
        variance = sum(((sample - mean) ** 2 for sample in samples), Decimal(0))
        deviation = (variance / Decimal(trials - 1)).sqrt()
    tail = (Decimal(1) - coverage) / 2
    return MonteCarloResult(
        trials=trials,
        mean=mean,
        standard_deviation=deviation,
        coverage_low=_quantile(samples, tail),
        coverage_high=_quantile(samples, Decimal(1) - tail),
        coverage_probability=coverage,
    )


def analytic_combined(components: list[Decimal]) -> Decimal:
    """Root-sum-of-squares combined standard uncertainty."""
    if not components:
        raise ValidationError("combined uncertainty needs at least one component")
    with localcontext() as context:
        context.prec = 40
        return sum((component**2 for component in components), Decimal(0)).sqrt()
