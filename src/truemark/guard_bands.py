"""Guard-band decision variants at named false-accept risk levels.

The stored ``guard_band`` rule (see :mod:`truemark.decisions`) uses
the whole expanded uncertainty ``U`` as its guard band. This module
answers the neighbouring question a reviewer actually asks: *how
would this reading decide if we only tolerated a specific
false-accept risk alpha at the acceptance limit?*

For a target one-sided risk ``alpha``, the guard width is
``w = z(1 - alpha) * u`` where ``u = U / k`` is the standard
uncertainty behind the point's expanded uncertainty (``k`` defaults
to 2, the coverage factor budgets here are reported at). Acceptance
limits sit ``w`` inside the tolerance limits and rejection limits
``w`` outside them; between the two the outcome is indeterminate,
exactly as under the stored rule. At ``alpha = 0.025`` the width is
``0.98 * U``, so that level nearly reproduces the stored rule; the
other levels show what a stricter or looser risk appetite would do
to the same readings. Nothing here rewrites a job's recorded rule —
these are comparison variants for review, not a second verdict.
"""

import math
from decimal import Decimal, InvalidOperation
from typing import NamedTuple

from truemark.decisions import decide
from truemark.errors import ValidationError
from truemark.specs import Decision, MeasurementPoint


class AlphaLevel(NamedTuple):
    """One supported risk level and its normal quantile."""

    alpha: Decimal
    z_value: Decimal
    label: str

    @property
    def width_multiple_of_expanded(self) -> Decimal:
        """Guard width as a multiple of ``U`` when ``U`` is at ``k = 2``."""
        return self.z_value / DEFAULT_COVERAGE_FACTOR


# One-sided standard-normal quantiles z(1 - alpha), four decimals.
ALPHA_LEVELS: tuple[AlphaLevel, ...] = (
    AlphaLevel(Decimal("0.10"), Decimal("1.2816"), "10% false-accept risk"),
    AlphaLevel(Decimal("0.05"), Decimal("1.6449"), "5% false-accept risk"),
    AlphaLevel(Decimal("0.025"), Decimal("1.9600"), "2.5% false-accept risk"),
    AlphaLevel(Decimal("0.01"), Decimal("2.3263"), "1% false-accept risk"),
    AlphaLevel(Decimal("0.001"), Decimal("3.0902"), "0.1% false-accept risk"),
)

DEFAULT_COVERAGE_FACTOR = Decimal("2")


def alpha_level(alpha: Decimal) -> AlphaLevel:
    """The supported level for an exact alpha, or a refusal listing them."""
    for level in ALPHA_LEVELS:
        if level.alpha == alpha:
            return level
    supported = ", ".join(str(level.alpha) for level in ALPHA_LEVELS)
    raise ValidationError(f"alpha must be one of {supported}; got {alpha}")


def parse_alpha(value: str) -> AlphaLevel:
    """Parse ``0.05`` or ``5%`` into a supported alpha level."""
    text = value.strip()
    try:
        alpha = Decimal(text[:-1].strip()) / 100 if text.endswith("%") else Decimal(text)
    except InvalidOperation:
        raise ValidationError(f"alpha must be a number or percent; got {value!r}") from None
    if not alpha.is_finite():
        raise ValidationError(f"alpha must be finite; got {value!r}")
    return alpha_level(alpha)


def guard_width(
    uncertainty: Decimal,
    level: AlphaLevel,
    *,
    coverage_factor: Decimal = DEFAULT_COVERAGE_FACTOR,
) -> Decimal:
    """Guard width ``z * U / k`` for one alpha level, exact Decimal."""
    if uncertainty < 0:
        raise ValidationError("uncertainty must not be negative")
    if coverage_factor <= 0:
        raise ValidationError("coverage_factor must be positive")
    return level.z_value * uncertainty / coverage_factor


class GuardBandDecision(NamedTuple):
    alpha: Decimal
    z_value: Decimal
    guard_width: Decimal
    acceptance_low: Decimal
    acceptance_high: Decimal
    rejection_low: Decimal
    rejection_high: Decimal
    decision: Decision
    acceptance_empty: bool
    specific_risk_pct: float


def _specific_risk_pct(margin: Decimal, standard_uncertainty: Decimal) -> float:
    """Approx. one-sided risk that the true value crosses the near limit.

    ``margin`` is signed distance inside tolerance. This is the one
    float in the module: a normal tail probability for review, never
    an input to the pass/fail limits, which stay exact Decimal.
    """
    if standard_uncertainty <= 0:
        return 0.0 if margin >= 0 else 100.0
    tail = 0.5 * math.erfc(float(margin / standard_uncertainty) / math.sqrt(2.0))
    return round(100.0 * tail, 4)


def decide_at_alpha(
    *,
    nominal: Decimal,
    tolerance_plus: Decimal,
    tolerance_minus: Decimal,
    uncertainty: Decimal,
    measured: Decimal,
    level: AlphaLevel,
    coverage_factor: Decimal = DEFAULT_COVERAGE_FACTOR,
) -> GuardBandDecision:
    """Decide one reading under the guard band for ``level``.

    Pass inside the acceptance limits (inclusive), fail beyond the
    rejection limits, indeterminate in the guard zones between. When
    the guard width exceeds half the tolerance span the acceptance
    interval is empty: nothing can pass at that risk level with that
    uncertainty, which is reported rather than hidden.
    """
    # Reuse the stored rule's validation so both paths refuse alike.
    base = decide(
        nominal=nominal,
        tolerance_plus=tolerance_plus,
        tolerance_minus=tolerance_minus,
        uncertainty=uncertainty,
        measured=measured,
    )
    width = guard_width(uncertainty, level, coverage_factor=coverage_factor)
    acceptance_low = base.lower_limit + width
    acceptance_high = base.upper_limit - width
    rejection_low = base.lower_limit - width
    rejection_high = base.upper_limit + width
    if acceptance_low <= measured <= acceptance_high:
        decision = Decision.PASS
    elif measured < rejection_low or measured > rejection_high:
        decision = Decision.FAIL
    else:
        decision = Decision.INDETERMINATE
    return GuardBandDecision(
        alpha=level.alpha,
        z_value=level.z_value,
        guard_width=width,
        acceptance_low=acceptance_low,
        acceptance_high=acceptance_high,
        rejection_low=rejection_low,
        rejection_high=rejection_high,
        decision=decision,
        acceptance_empty=acceptance_low > acceptance_high,
        specific_risk_pct=_specific_risk_pct(base.margin, uncertainty / coverage_factor),
    )


def decide_point_at_alpha(
    point: MeasurementPoint,
    *,
    measured: Decimal,
    level: AlphaLevel,
    coverage_factor: Decimal = DEFAULT_COVERAGE_FACTOR,
) -> GuardBandDecision:
    """Decide one point's reading at one alpha level."""
    return decide_at_alpha(
        nominal=point.nominal,
        tolerance_plus=point.tolerance_plus,
        tolerance_minus=point.tolerance_minus,
        uncertainty=point.uncertainty,
        measured=measured,
        level=level,
        coverage_factor=coverage_factor,
    )


def compare_point(
    point: MeasurementPoint,
    *,
    measured: Decimal,
    coverage_factor: Decimal = DEFAULT_COVERAGE_FACTOR,
) -> list[GuardBandDecision]:
    """One reading decided at every supported alpha, loosest first."""
    return [
        decide_point_at_alpha(
            point, measured=measured, level=level, coverage_factor=coverage_factor
        )
        for level in ALPHA_LEVELS
    ]


def compare_reading(
    *,
    nominal: Decimal,
    tolerance_plus: Decimal,
    tolerance_minus: Decimal,
    uncertainty: Decimal,
    measured: Decimal,
    alphas: tuple[AlphaLevel, ...] | None = None,
    coverage_factor: Decimal = DEFAULT_COVERAGE_FACTOR,
) -> list[GuardBandDecision]:
    """One bare reading decided at each chosen alpha, loosest first.

    The calculator behind ``measurement guard-band``: no job or
    point needs to exist, so a reviewer can ask what a prospective
    reading would decide before anything is recorded.
    """
    levels = alphas if alphas is not None else ALPHA_LEVELS
    if not levels:
        raise ValidationError("at least one alpha level is required")
    return [
        decide_at_alpha(
            nominal=nominal,
            tolerance_plus=tolerance_plus,
            tolerance_minus=tolerance_minus,
            uncertainty=uncertainty,
            measured=measured,
            level=level,
            coverage_factor=coverage_factor,
        )
        for level in levels
    ]
