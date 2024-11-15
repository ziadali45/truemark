"""Uncertainty-aware pass/fail decisions under a recorded decision rule.

Two rules are supported, and the rule a job was decided under is stored
with the job and its certificate, because the same reading can pass
under one and be indeterminate under the other:

- ``guard_band`` (default): a reading passes only when the whole
  uncertainty interval lies inside the tolerance band, and fails only
  when the whole interval lies outside it. A straddling interval is
  ``indeterminate`` rather than a coin-flip pass.
- ``simple``: simple acceptance (shared risk) — the reading itself is
  compared with the tolerance limits and uncertainty does not tighten
  acceptance. There is no indeterminate outcome under this rule.
"""

from decimal import Decimal
from enum import Enum
from typing import NamedTuple

from truemark.errors import ValidationError
from truemark.specs import Decision, MeasurementPoint


class DecisionRule(str, Enum):
    GUARD_BAND = "guard_band"
    SIMPLE = "simple"


def parse_decision_rule(value: str) -> DecisionRule:
    try:
        return DecisionRule(value.strip().lower())
    except ValueError:
        names = ", ".join(rule.value for rule in DecisionRule)
        raise ValidationError(f"decision rule must be one of: {names}; got {value!r}") from None


class PointDecision(NamedTuple):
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
    rule: DecisionRule = DecisionRule.GUARD_BAND,
) -> PointDecision:
    if tolerance_plus <= 0:
        raise ValidationError("tolerance_plus must be positive")
    if tolerance_minus <= 0:
        raise ValidationError("tolerance_minus must be positive")
    if uncertainty < 0:
        raise ValidationError("uncertainty must not be negative")
    lower = nominal - tolerance_minus
    upper = nominal + tolerance_plus
    if rule is DecisionRule.SIMPLE:
        decision = Decision.PASS if lower <= measured <= upper else Decision.FAIL
        return PointDecision(
            decision=decision,
            error=measured - nominal,
            lower_limit=lower,
            upper_limit=upper,
            margin=min(measured - lower, upper - measured),
        )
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


def decide_point(
    point: MeasurementPoint,
    *,
    phase: str,
    rule: DecisionRule = DecisionRule.GUARD_BAND,
) -> PointDecision | None:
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
        rule=rule,
    )


def overall_decision(
    points: list[MeasurementPoint], *, rule: DecisionRule = DecisionRule.GUARD_BAND
) -> Decision:
    """Combine as-left decisions (falling back to as-found when unadjusted).

    Any fail fails the job; otherwise any indeterminate or unmeasured point
    makes the outcome indeterminate; only all-pass points pass. An empty
    point list is indeterminate, never a vacuous pass. Under simple
    acceptance an unmeasured point is still indeterminate: no rule can
    decide a reading that was never taken.
    """
    if not points:
        return Decision.INDETERMINATE
    saw_indeterminate = False
    for point in points:
        result = decide_point(point, phase="as_left", rule=rule) or decide_point(
            point, phase="as_found", rule=rule
        )
        if result is None or result.decision is Decision.INDETERMINATE:
            saw_indeterminate = True
        elif result.decision is Decision.FAIL:
            return Decision.FAIL
    return Decision.INDETERMINATE if saw_indeterminate else Decision.PASS
