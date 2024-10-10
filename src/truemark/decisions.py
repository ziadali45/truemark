"""Uncertainty-aware pass/fail decisions (guard-banded acceptance).

A reading passes only when the whole uncertainty interval lies inside the
tolerance band, and fails only when the whole interval lies outside it.
When the interval straddles a limit the honest answer is ``indeterminate``
rather than a coin-flip pass — this mirrors guard-banding practice in
calibration laboratories (acceptance limits tightened by uncertainty).
"""

from dataclasses import dataclass
from decimal import Decimal

from truemark.errors import ValidationError
from truemark.specs import Decision, MeasurementPoint


@dataclass(frozen=True)
class PointDecision:
    decision: Decision
    error: Decimal
    lower_limit: Decimal
    upper_limit: Decimal
    margin: Decimal


def decide(
    *,
    nominal: Decimal,
    tolerance_plus: Decimal,
    tolerance_minus: Decimal,
    uncertainty: Decimal,
    measured: Decimal,
) -> PointDecision:
    if tolerance_plus <= 0:
        raise ValidationError("tolerance_plus must be positive")
    if tolerance_minus <= 0:
        raise ValidationError("tolerance_minus must be positive")
    if uncertainty < 0:
        raise ValidationError("uncertainty must not be negative")
    lower = nominal - tolerance_minus
    upper = nominal + tolerance_plus
    interval_low = measured - uncertainty
    interval_high = measured + uncertainty
    if interval_low >= lower and interval_high <= upper:
        decision = Decision.PASS
    elif interval_high < lower or interval_low > upper:
        decision = Decision.FAIL
    else:
        decision = Decision.INDETERMINATE
    # Margin is the distance from the nearest tolerance limit, signed so a
    # positive value means the reading itself is inside the band.
    margin = min(measured - lower, upper - measured)
    return PointDecision(
        decision=decision,
        error=measured - nominal,
        lower_limit=lower,
        upper_limit=upper,
        margin=margin,
    )


def decide_point(point: MeasurementPoint, *, phase: str) -> PointDecision | None:
    """Decide the as-found or as-left reading; ``None`` when not recorded."""
    if phase == "as_found":
        measured = point.as_found
    elif phase == "as_left":
        measured = point.as_left
    else:
        raise ValidationError(f"phase must be 'as_found' or 'as_left', got {phase!r}")
    if measured is None:
        return None
    return decide(
        nominal=point.nominal,
        tolerance_plus=point.tolerance_plus,
        tolerance_minus=point.tolerance_minus,
        uncertainty=point.uncertainty,
        measured=measured,
    )


def overall_decision(points: list[MeasurementPoint]) -> Decision:
    """Combine as-left decisions (falling back to as-found when unadjusted).

    Any fail fails the job; otherwise any indeterminate or unmeasured point
    makes the outcome indeterminate; only all-pass points pass. An empty
    point list is indeterminate, never a vacuous pass.
    """
    if not points:
        return Decision.INDETERMINATE
    saw_indeterminate = False
    for point in points:
        result = decide_point(point, phase="as_left") or decide_point(point, phase="as_found")
        if result is None or result.decision is Decision.INDETERMINATE:
            saw_indeterminate = True
        elif result.decision is Decision.FAIL:
            return Decision.FAIL
    return Decision.INDETERMINATE if saw_indeterminate else Decision.PASS
