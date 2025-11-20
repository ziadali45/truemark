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

from decimal import Decimal, InvalidOperation
from typing import NamedTuple

from truemark.errors import ValidationError


class AlphaLevel(NamedTuple):
    """One supported risk level and its normal quantile."""

    alpha: Decimal
    z_value: Decimal
    label: str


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
