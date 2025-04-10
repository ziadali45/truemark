"""Significant-figure rounding for reported uncertainties.

Uncertainty is reported to at most two significant figures,
and the result is rounded to the same decimal place. Doing
this with Decimal quantize keeps the reported pair honest:
no trailing digits implying precision the laboratory does
not have.
"""

from decimal import ROUND_HALF_UP, Decimal, localcontext

from truemark.errors import ValidationError


def _exponent(value: Decimal) -> int:
    """Decimal exponent of the most significant digit."""
    return value.adjusted()


def round_uncertainty(uncertainty: Decimal, *, figures: int = 2) -> Decimal:
    """Round an uncertainty up-front to ``figures`` significant digits."""
    if uncertainty <= 0:
        raise ValidationError("uncertainty must be positive")
    if figures not in (1, 2):
        raise ValidationError("uncertainty figures must be 1 or 2")
    quantum = Decimal(1).scaleb(_exponent(uncertainty) - figures + 1)
    return uncertainty.quantize(quantum, rounding=ROUND_HALF_UP)


def round_result_to_uncertainty(result: Decimal, uncertainty: Decimal) -> Decimal:
    """Round a result to the decimal place of its uncertainty."""
    if uncertainty <= 0:
        raise ValidationError("uncertainty must be positive")
    exponent = uncertainty.as_tuple().exponent
    quantum = Decimal(1).scaleb(exponent if isinstance(exponent, int) else 0)
    return result.quantize(quantum, rounding=ROUND_HALF_UP)


def format_measurement(
    result: Decimal, uncertainty: Decimal, *, unit: str = "", figures: int = 2
) -> str:
    """``10.02 ± 0.05 mm`` style reporting pair."""
    rounded_uncertainty = round_uncertainty(uncertainty, figures=figures)
    rounded_result = round_result_to_uncertainty(result, rounded_uncertainty)
    suffix = f" {unit}" if unit else ""
    return f"{rounded_result} ± {rounded_uncertainty}{suffix}"


def relative_uncertainty_percent(result: Decimal, uncertainty: Decimal) -> Decimal:
    """Uncertainty as a percentage of the result magnitude."""
    if result == 0:
        raise ValidationError("relative uncertainty needs a non-zero result")
    with localcontext() as context:
        context.prec = 40
        return abs(uncertainty / result) * Decimal(100)
