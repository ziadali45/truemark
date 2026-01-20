"""Dixon Q test for a single outlier in a small replicate set.

Dixon's Q is the gap between the suspect extreme and its nearest
neighbour divided by a range variant. Which range is honest
depends on the sample size: for 3-7 replicates the full range
(r10) is used; for 8-10 the opposite extreme is dropped from the
range (r11), because a second wild reading at the far end would
otherwise inflate the denominator and mask the suspect. Larger
sets are Grubbs territory (see ``grubbs``) and are refused here
rather than extrapolated past the published table.

Critical values are the two-sided 95% table (Dixon 1951,
Rorabacher 1991). Only the more extreme end — the one with the
larger gap to its neighbour — is tested, matching how the test
is applied to a suspect reading in practice.
"""

from decimal import Decimal
from typing import NamedTuple

from truemark.errors import ValidationError

# Two-sided 95% critical values by sample size.
_CRITICAL_95PCT: dict[int, Decimal] = {
    3: Decimal("0.970"),
    4: Decimal("0.829"),
    5: Decimal("0.710"),
    6: Decimal("0.625"),
    7: Decimal("0.568"),
    8: Decimal("0.608"),
    9: Decimal("0.564"),
    10: Decimal("0.530"),
}


class DixonResult(NamedTuple):
    sample_size: int
    variant: str
    suspect: Decimal
    statistic: Decimal
    critical: Decimal
    is_outlier: bool


def dixon_test(values: list[Decimal]) -> DixonResult:
    """Test the more extreme end of the sample at the 95% level."""
    n = len(values)
    if n not in _CRITICAL_95PCT:
        raise ValidationError(
            f"Dixon table covers sample sizes {min(_CRITICAL_95PCT)}-"
            f"{max(_CRITICAL_95PCT)} (tabulated only); got {n}"
        )
    ordered = sorted(values)
    if ordered[0] == ordered[-1]:
        raise ValidationError("all values identical; Dixon statistic undefined")
    low_gap = ordered[1] - ordered[0]
    high_gap = ordered[-1] - ordered[-2]
    variant = "r10" if n <= 7 else "r11"
    if high_gap >= low_gap:
        suspect = ordered[-1]
        gap = high_gap
        spread = ordered[-1] - ordered[0] if variant == "r10" else ordered[-1] - ordered[1]
    else:
        suspect = ordered[0]
        gap = low_gap
        spread = ordered[-1] - ordered[0] if variant == "r10" else ordered[-2] - ordered[0]
    statistic = gap / spread
    critical = _CRITICAL_95PCT[n]
    return DixonResult(
        sample_size=n,
        variant=variant,
        suspect=suspect,
        statistic=statistic,
        critical=critical,
        is_outlier=statistic > critical,
    )
