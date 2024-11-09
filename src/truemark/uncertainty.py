"""Measurement uncertainty budgets (GUM-style, exact Decimal arithmetic).

A budget lists the uncertainty components of a calibration procedure.
Each component carries an estimate and the distribution assumed for it;
the standard uncertainty is the estimate divided by the distribution's
divisor (rectangular ``sqrt(3)``, triangular ``sqrt(6)``, U-shaped
``sqrt(2)``; a normal estimate is already a standard deviation, divisor
1). The combined standard uncertainty is the root-sum-square of the
sensitivity-weighted standard uncertainties, and the expanded
uncertainty is ``U = k * u_c`` for a coverage factor ``k`` (default 2,
approximately 95% for a normal measurand).

All arithmetic is Decimal. Square roots use the default 28-digit
context, far beyond the two significant figures an expanded uncertainty
is reported to. Reporting rounds ``U`` *up* to two significant figures,
never down: understating uncertainty is the one rounding error a
calibration laboratory must not make.
"""

from decimal import ROUND_CEILING, Decimal, localcontext
from enum import Enum
from typing import NamedTuple

from truemark.errors import ValidationError


class ComponentKind(str, Enum):
    TYPE_A = "type_a"
    TYPE_B = "type_b"


class Distribution(str, Enum):
    NORMAL = "normal"
    RECTANGULAR = "rectangular"
    TRIANGULAR = "triangular"
    U_SHAPED = "u_shaped"


_DIVISOR_SQUARES: dict[Distribution, int] = {
    Distribution.NORMAL: 1,
    Distribution.RECTANGULAR: 3,
    Distribution.TRIANGULAR: 6,
    Distribution.U_SHAPED: 2,
}


def divisor(distribution: Distribution) -> Decimal:
    """Divisor converting a half-width estimate to a standard uncertainty."""
    return Decimal(_DIVISOR_SQUARES[distribution]).sqrt()


class BudgetComponent(NamedTuple):
    name: str
    kind: ComponentKind
    distribution: Distribution
    estimate: Decimal
    sensitivity: Decimal = Decimal(1)
    degrees_of_freedom: int | None = None

    @property
    def standard_uncertainty(self) -> Decimal:
        return self.estimate / divisor(self.distribution)

    @property
    def contribution(self) -> Decimal:
        """Sensitivity-weighted standard uncertainty, ``c_i * u_i``."""
        return self.sensitivity * self.standard_uncertainty


def round_up_two_significant(value: Decimal) -> Decimal:
    """Round up (away from zero) to two significant figures."""
    if value == 0:
        return Decimal(0)
    if value < 0 or not value.is_finite():
        raise ValidationError(f"cannot report uncertainty {value}")
    exponent = value.adjusted() - 1  # place value of the second figure
    quantum = Decimal(1).scaleb(exponent)
    units = (value / quantum).to_integral_value(rounding=ROUND_CEILING)
    return units * quantum


class BudgetResult(NamedTuple):
    components: tuple[BudgetComponent, ...]
    combined: Decimal
    coverage_factor: Decimal
    expanded: Decimal
    expanded_reported: Decimal
    effective_degrees_of_freedom: Decimal | None

    def variance_share(self, component: BudgetComponent) -> Decimal:
        """Fraction of the combined variance due to one component."""
        if self.combined == 0:
            return Decimal(0)
        return (component.contribution**2) / (self.combined**2)


def _validate_component(component: BudgetComponent) -> None:
    if not component.name.strip():
        raise ValidationError("uncertainty component name must not be blank")
    if component.estimate < 0 or not component.estimate.is_finite():
        raise ValidationError(f"component {component.name!r} estimate must be finite, >= 0")
    if component.sensitivity == 0 or not component.sensitivity.is_finite():
        raise ValidationError(f"component {component.name!r} sensitivity must be non-zero")
    dof = component.degrees_of_freedom
    if dof is not None and (isinstance(dof, bool) or dof < 1):
        raise ValidationError(f"component {component.name!r} degrees_of_freedom must be >= 1")


def compute_budget(
    components: list[BudgetComponent] | tuple[BudgetComponent, ...],
    *,
    coverage_factor: Decimal = Decimal(2),
) -> BudgetResult:
    """Combine components into ``u_c`` and ``U``; empty budgets refuse."""
    if not components:
        raise ValidationError("an uncertainty budget needs at least one component")
    if coverage_factor <= 0 or not coverage_factor.is_finite():
        raise ValidationError(f"coverage factor must be positive, got {coverage_factor}")
    names = [component.name for component in components]
    if len(set(names)) != len(names):
        raise ValidationError("uncertainty component names must be unique in a budget")
    for component in components:
        _validate_component(component)
    with localcontext() as context:
        context.prec = 40
        variance = sum((c.contribution**2 for c in components), Decimal(0))
        combined = variance.sqrt()
        expanded = coverage_factor * combined
        effective = _effective_degrees_of_freedom(components, combined)
    return BudgetResult(
        components=tuple(components),
        combined=combined,
        coverage_factor=coverage_factor,
        expanded=expanded,
        expanded_reported=round_up_two_significant(expanded),
        effective_degrees_of_freedom=effective,
    )


def _effective_degrees_of_freedom(
    components: list[BudgetComponent] | tuple[BudgetComponent, ...], combined: Decimal
) -> Decimal | None:
    """Welch-Satterthwaite effective degrees of freedom.

    Only defined when every component states its degrees of freedom and
    the combined uncertainty is non-zero; otherwise ``None`` rather than
    an invented number.
    """
    if combined == 0 or any(c.degrees_of_freedom is None for c in components):
        return None
    denominator = sum(
        (c.contribution**4 / Decimal(c.degrees_of_freedom or 1) for c in components),
        Decimal(0),
    )
    if denominator == 0:
        return None
    return (combined**4) / denominator
