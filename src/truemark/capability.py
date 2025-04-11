"""Process capability indices Cp and Cpk.

Capability compares process spread with specification width.
Cp ignores centring; Cpk penalises a mean shifted toward one
limit. Both need a stable process and a defensible sigma
estimate, so the inputs are explicit and validated.
"""

from decimal import Decimal, localcontext
from typing import NamedTuple

from truemark.errors import ValidationError


class Capability(NamedTuple):
    cp: Decimal
    cpu: Decimal
    cpl: Decimal
    cpk: Decimal
    verdict: str


def capability(
    *,
    mean: Decimal,
    sigma: Decimal,
    lower_limit: Decimal,
    upper_limit: Decimal,
) -> Capability:
    if sigma <= 0:
        raise ValidationError("sigma must be positive")
    if upper_limit <= lower_limit:
        raise ValidationError("upper limit must exceed lower limit")
    with localcontext() as context:
        context.prec = 40
        cp = (upper_limit - lower_limit) / (Decimal(6) * sigma)
        cpu = (upper_limit - mean) / (Decimal(3) * sigma)
        cpl = (mean - lower_limit) / (Decimal(3) * sigma)
    cpk = min(cpu, cpl)
    verdict = (
        "capable"
        if cpk >= Decimal("1.33")
        else ("marginal" if cpk >= Decimal(1) else "not capable")
    )
    return Capability(cp=cp, cpu=cpu, cpl=cpl, cpk=cpk, verdict=verdict)


def sigma_from_range(average_range: Decimal, subgroup_size: int) -> Decimal:
    """Short-term sigma estimate from an average subgroup range."""
    d2 = {
        2: Decimal("1.128"),
        3: Decimal("1.693"),
        4: Decimal("2.059"),
        5: Decimal("2.326"),
        6: Decimal("2.534"),
        7: Decimal("2.704"),
        8: Decimal("2.847"),
        9: Decimal("2.970"),
        10: Decimal("3.078"),
    }
    if subgroup_size not in d2:
        raise ValidationError("subgroup size must be between 2 and 10")
    if average_range < 0:
        raise ValidationError("average range must not be negative")
    return average_range / d2[subgroup_size]
