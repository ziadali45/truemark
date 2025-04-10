"""Tolerance stack-up for assemblies of calibrated parts.

Worst-case stack-up adds tolerances arithmetically; the
statistical (root-sum-of-squares) stack-up assumes independent
variation. Reporting both bounds the assembly risk honestly:
designs that pass statistically but fail worst-case need a
documented decision, not silent optimism.
"""

from decimal import Decimal, localcontext
from typing import NamedTuple

from truemark.errors import ValidationError


class StackUp(NamedTuple):
    nominal_total: Decimal
    worst_case_tolerance: Decimal
    statistical_tolerance: Decimal
    contributors: int
    dominant_share_percent: Decimal


def stack_up(parts: list[tuple[Decimal, Decimal]]) -> StackUp:
    """Combine (nominal, ±tolerance) parts into an assembly stack-up."""
    if not parts:
        raise ValidationError("stack-up needs at least one part")
    if any(tolerance < 0 for _, tolerance in parts):
        raise ValidationError("tolerances must not be negative")
    nominal_total = sum((nominal for nominal, _ in parts), Decimal(0))
    worst_case = sum((tolerance for _, tolerance in parts), Decimal(0))
    with localcontext() as context:
        context.prec = 40
        statistical = sum((tolerance**2 for _, tolerance in parts), Decimal(0)).sqrt()
        dominant = max(tolerance for _, tolerance in parts)
        share = (
            (dominant**2) / sum((tolerance**2 for _, tolerance in parts), Decimal(0)) * Decimal(100)
            if statistical
            else Decimal(0)
        )
    return StackUp(
        nominal_total=nominal_total,
        worst_case_tolerance=worst_case,
        statistical_tolerance=statistical,
        contributors=len(parts),
        dominant_share_percent=share,
    )


def fits_within(stack: StackUp, *, limit: Decimal, statistical: bool = False) -> bool:
    """Whether the stack-up tolerance fits an assembly limit."""
    tolerance = stack.statistical_tolerance if statistical else stack.worst_case_tolerance
    return tolerance <= limit
