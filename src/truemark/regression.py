"""Least-squares drift regression with exact Decimal arithmetic.

Instrument drift is usually modelled as a straight line in
time. This module fits that line without floating point:
slope and intercept are exact rationals carried as Decimals,
residuals are reported per point, and the predicted crossing
of a tolerance limit is solved directly from the fit.
"""

from decimal import Decimal, localcontext
from typing import NamedTuple

from truemark.errors import ValidationError


class DriftFit(NamedTuple):
    slope_per_day: Decimal
    intercept: Decimal
    points: int
    max_residual: Decimal
    r_squared: Decimal


def fit_drift(days: list[Decimal], deviations: list[Decimal]) -> DriftFit:
    """Ordinary least squares of deviation against elapsed days."""
    if len(days) != len(deviations):
        raise ValidationError("days and deviations must have the same length")
    if len(days) < 3:
        raise ValidationError("drift fit needs at least 3 points")
    count = Decimal(len(days))
    mean_x = sum(days, Decimal(0)) / count
    mean_y = sum(deviations, Decimal(0)) / count
    sxx = sum(((day - mean_x) ** 2 for day in days), Decimal(0))
    if sxx == 0:
        raise ValidationError("drift fit needs distinct day values")
    sxy = sum(
        ((day - mean_x) * (dev - mean_y) for day, dev in zip(days, deviations, strict=True)),
        Decimal(0),
    )
    slope = sxy / sxx
    intercept = mean_y - slope * mean_x
    residuals = [dev - (intercept + slope * day) for day, dev in zip(days, deviations, strict=True)]
    ss_res = sum((residual**2 for residual in residuals), Decimal(0))
    ss_tot = sum(((dev - mean_y) ** 2 for dev in deviations), Decimal(0))
    r_squared = Decimal(1) - ss_res / ss_tot if ss_tot else Decimal(1)
    return DriftFit(
        slope_per_day=slope,
        intercept=intercept,
        points=len(days),
        max_residual=max(abs(residual) for residual in residuals),
        r_squared=r_squared,
    )


def predict(fit: DriftFit, day: Decimal) -> Decimal:
    """Predicted deviation on a given elapsed day."""
    return fit.intercept + fit.slope_per_day * day


def crossing_day(fit: DriftFit, limit: Decimal) -> Decimal | None:
    """Elapsed day the fitted line reaches ``limit``, if it moves toward it."""
    if fit.slope_per_day == 0:
        return None
    day = (limit - fit.intercept) / fit.slope_per_day
    return day if day >= 0 else None


def prediction_interval_half_width(
    fit: DriftFit, days: list[Decimal], day: Decimal, *, coverage: Decimal = Decimal(2)
) -> Decimal:
    """Approximate prediction half-width at ``day`` from residual spread."""
    if fit.points < 3:
        raise ValidationError("prediction interval needs at least 3 fitted points")
    with localcontext() as context:
        context.prec = 40
        mean_x = sum(days, Decimal(0)) / Decimal(len(days))
        sxx = sum(((value - mean_x) ** 2 for value in days), Decimal(0))
        residual_variance = (fit.max_residual**2) / Decimal(fit.points - 2)
        leverage = Decimal(1) + Decimal(1) / Decimal(fit.points)
        if sxx:
            leverage += (day - mean_x) ** 2 / sxx
        return coverage * (residual_variance * leverage).sqrt()
