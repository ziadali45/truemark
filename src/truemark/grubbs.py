"""Grubbs test for a single outlier in replicate measurements.

When a calibration run produces one reading far from the rest, the
question is whether it is an outlier or honest scatter. The Grubbs
statistic G is the largest absolute deviation from the mean divided by
the sample standard deviation; critical values come from the published
two-sided 5% table (Grubbs 1969), interpolated never — sample sizes
outside the table are refused rather than extrapolated.
"""

from decimal import Decimal
from typing import NamedTuple

from truemark.errors import ValidationError

# Two-sided 5% critical values by sample size.
_CRITICAL_5PCT: dict[int, Decimal] = {
    3: Decimal("1.155"),
    4: Decimal("1.481"),
    5: Decimal("1.715"),
    6: Decimal("1.887"),
    7: Decimal("2.020"),
    8: Decimal("2.126"),
    9: Decimal("2.215"),
    10: Decimal("2.290"),
    11: Decimal("2.355"),
    12: Decimal("2.412"),
    13: Decimal("2.462"),
    14: Decimal("2.507"),
    15: Decimal("2.549"),
    16: Decimal("2.586"),
    17: Decimal("2.620"),
    18: Decimal("2.651"),
    19: Decimal("2.681"),
    20: Decimal("2.709"),
    25: Decimal("2.822"),
    30: Decimal("2.908"),
}


class GrubbsResult(NamedTuple):
    sample_size: int
    mean: Decimal
    sample_sd: Decimal
    suspect: Decimal
    statistic: Decimal
    critical: Decimal
    is_outlier: bool


def grubbs_test(values: list[Decimal]) -> GrubbsResult:
    """Test the most extreme value against the 5% Grubbs critical value."""
    n = len(values)
    if n not in _CRITICAL_5PCT:
        raise ValidationError(
            f"Grubbs table covers sample sizes {min(_CRITICAL_5PCT)}-"
            f"{max(_CRITICAL_5PCT)} (tabulated only); got {n}"
        )
    mean = sum(values, Decimal(0)) / n
    variance = sum(((value - mean) ** 2 for value in values), Decimal(0)) / (n - 1)
    if variance == 0:
        raise ValidationError("all values identical; Grubbs statistic undefined")
    sd = variance.sqrt()
    suspect = max(values, key=lambda value: abs(value - mean))
    statistic = abs(suspect - mean) / sd
    critical = _CRITICAL_5PCT[n]
    return GrubbsResult(
        sample_size=n,
        mean=mean,
        sample_sd=sd,
        suspect=suspect,
        statistic=statistic,
        critical=critical,
        is_outlier=statistic > critical,
    )


def without_outlier(values: list[Decimal]) -> tuple[list[Decimal], GrubbsResult]:
    """Return the sample with a flagged outlier removed (once), plus result."""
    result = grubbs_test(values)
    if not result.is_outlier:
        return list(values), result
    remaining = list(values)
    remaining.remove(result.suspect)
    return remaining, result
