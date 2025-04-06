"""Shewhart control charts for reference-standard check values.

Repeated check measurements of a stable standard should vary
only by measurement noise. This module computes centre line
and control limits from a baseline, then flags out-of-control
signals using the classic Western Electric style rules:
one point beyond 3 sigma, two of three beyond 2 sigma on the
same side, and runs of eight on one side of the centre line.
All arithmetic is exact Decimal; sigma uses a high-precision
square root.
"""

from decimal import Decimal, localcontext
from typing import NamedTuple

from truemark.errors import ValidationError


class ControlLimits(NamedTuple):
    centre: Decimal
    sigma: Decimal
    upper_warning: Decimal
    lower_warning: Decimal
    upper_action: Decimal
    lower_action: Decimal
    baseline_points: int


class Signal(NamedTuple):
    position: int
    value: Decimal
    rule: str
    detail: str


def _mean(values: list[Decimal]) -> Decimal:
    return sum(values, Decimal(0)) / Decimal(len(values))


def control_limits(baseline: list[Decimal]) -> ControlLimits:
    """Centre line and 2/3-sigma limits from baseline check values."""
    if len(baseline) < 5:
        raise ValidationError("control chart baseline needs at least 5 points")
    centre = _mean(baseline)
    with localcontext() as context:
        context.prec = 40
        variance = _mean([(value - centre) ** 2 for value in baseline])
        sigma = variance.sqrt()
    if sigma == 0:
        raise ValidationError("baseline has zero variation; limits are undefined")
    return ControlLimits(
        centre=centre,
        sigma=sigma,
        upper_warning=centre + 2 * sigma,
        lower_warning=centre - 2 * sigma,
        upper_action=centre + 3 * sigma,
        lower_action=centre - 3 * sigma,
        baseline_points=len(baseline),
    )


def evaluate_series(values: list[Decimal], limits: ControlLimits) -> list[Signal]:
    """Apply the three signal rules to a series of check values."""
    signals: list[Signal] = []
    for index, value in enumerate(values):
        if value > limits.upper_action or value < limits.lower_action:
            signals.append(Signal(index, value, "beyond_action", "single point beyond 3 sigma"))
    for index in range(2, len(values)):
        window = values[index - 2 : index + 1]
        above = sum(1 for item in window if item > limits.upper_warning)
        below = sum(1 for item in window if item < limits.lower_warning)
        if above >= 2 or below >= 2:
            side = "above" if above >= 2 else "below"
            signals.append(
                Signal(
                    index,
                    values[index],
                    "two_of_three_warning",
                    f"two of three points beyond 2 sigma {side} centre",
                )
            )
    run_length = 0
    run_side = 0
    for index, value in enumerate(values):
        direction = 1 if value > limits.centre else (-1 if value < limits.centre else 0)
        if direction == 0:
            run_length = 0
            run_side = 0
            continue
        run_length = run_length + 1 if direction == run_side else 1
        run_side = direction
        if run_length == 8:
            signals.append(
                Signal(
                    index, value, "run_of_eight", "eight consecutive points on one side of centre"
                )
            )
    return sorted(signals, key=lambda signal: (signal.position, signal.rule))


def chart_summary(values: list[Decimal], limits: ControlLimits) -> dict[str, object]:
    signals = evaluate_series(values, limits)
    return {
        "points": len(values),
        "signals": len(signals),
        "in_control": not signals,
        "centre": format(limits.centre.normalize(), "f"),
        "sigma": format(limits.sigma.normalize(), "f"),
        "rules_triggered": sorted({signal.rule for signal in signals}),
    }
