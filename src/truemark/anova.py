"""One-way ANOVA for homogeneity and stability studies.

Proficiency-testing providers check that sample units are homogeneous
before dispatch: replicate measurements on several units are split into
between-unit and within-unit variance. A large F ratio means the units
differ more than repeatability explains, and the between-unit standard
deviation feeds the PT uncertainty budget. Arithmetic is exact Decimal
for the sums of squares; only the F ratio is rounded for reporting.
"""

from decimal import Decimal
from typing import NamedTuple

from truemark.errors import ValidationError


class AnovaResult(NamedTuple):
    groups: int
    observations: int
    grand_mean: Decimal
    ss_between: Decimal
    ss_within: Decimal
    df_between: int
    df_within: int
    ms_between: Decimal
    ms_within: Decimal
    f_ratio: Decimal
    between_sd: Decimal
    within_sd: Decimal


def _group_values(groups: list[list[Decimal]]) -> list[list[Decimal]]:
    if len(groups) < 2:
        raise ValidationError("ANOVA needs at least two groups")
    cleaned: list[list[Decimal]] = []
    for index, group in enumerate(groups):
        if len(group) < 2:
            raise ValidationError(f"group {index} needs at least two observations")
        cleaned.append(list(group))
    return cleaned


def one_way_anova(groups: list[list[Decimal]]) -> AnovaResult:
    """Split total variance into between-group and within-group parts."""
    cleaned = _group_values(groups)
    sizes = [len(group) for group in cleaned]
    total_n = sum(sizes)
    group_means = [sum(group, Decimal(0)) / len(group) for group in cleaned]
    grand_total = sum((sum(group, Decimal(0)) for group in cleaned), Decimal(0))
    grand_mean = grand_total / total_n
    ss_between = sum(
        (
            Decimal(size) * (mean - grand_mean) ** 2
            for size, mean in zip(sizes, group_means, strict=True)
        ),
        Decimal(0),
    )
    ss_within = sum(
        (
            (value - mean) ** 2
            for group, mean in zip(cleaned, group_means, strict=True)
            for value in group
        ),
        Decimal(0),
    )
    df_between = len(cleaned) - 1
    df_within = total_n - len(cleaned)
    ms_between = ss_between / df_between
    ms_within = ss_within / df_within
    if ms_within == 0:
        raise ValidationError("within-group variance is zero; F ratio undefined")
    # Between-group variance component (random-effects model), floored at 0.
    # Effective group size n0 (equals the group size when balanced).
    squares = sum((Decimal(size * size) for size in sizes), Decimal(0))
    n0 = (Decimal(total_n) - squares / total_n) / df_between
    between_var = (ms_between - ms_within) / n0
    if between_var < 0:
        between_var = Decimal(0)
    return AnovaResult(
        groups=len(cleaned),
        observations=total_n,
        grand_mean=grand_mean,
        ss_between=ss_between,
        ss_within=ss_within,
        df_between=df_between,
        df_within=df_within,
        ms_between=ms_between,
        ms_within=ms_within,
        f_ratio=ms_between / ms_within,
        between_sd=between_var.sqrt(),
        within_sd=ms_within.sqrt(),
    )


def homogeneity_ok(result: AnovaResult, *, max_between_fraction: Decimal) -> bool:
    """True when between-unit SD is a small fraction of within-unit SD."""
    if max_between_fraction < 0:
        raise ValidationError("max_between_fraction must not be negative")
    if result.within_sd == 0:
        return result.between_sd == 0
    return result.between_sd <= max_between_fraction * result.within_sd
