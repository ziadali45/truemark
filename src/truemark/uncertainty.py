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

from decimal import ROUND_CEILING, Decimal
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
