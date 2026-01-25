"""Dixon Q outlier test against hand-computed samples."""

from decimal import Decimal

import pytest

from truemark.dixon import dixon_test
from truemark.errors import ValidationError

D = Decimal


def test_clear_high_outlier_r10() -> None:
    # Sorted 10.0 10.1 10.2 10.3 14.0: gap 3.7, range 4.0, Q=0.925.
    result = dixon_test([D("10.0"), D("10.1"), D("10.2"), D("10.3"), D("14.0")])
    assert result.variant == "r10"
    assert result.suspect == D("14.0")
    assert result.statistic == D("0.925")
    assert result.critical == D("0.710")
    assert result.is_outlier


def test_honest_scatter_not_flagged() -> None:
    # Gaps 0.4 at both ends, range 1.6, Q=0.25 < 0.710.
    result = dixon_test([D("10.0"), D("10.4"), D("10.8"), D("11.2"), D("11.6")])
    assert result.statistic == D("0.25")
    assert not result.is_outlier


def test_low_outlier_flagged() -> None:
    # Sorted 6.0 10.0 10.1 10.2 10.3: gap 4.0, range 4.3, Q=0.9302...
    result = dixon_test([D("10.0"), D("10.1"), D("10.2"), D("10.3"), D("6.0")])
    assert result.suspect == D("6.0")
    assert result.statistic > D("0.93")
    assert result.is_outlier


def test_r11_variant_drops_opposite_extreme() -> None:
    # n=8: sorted 0.0 10.0 10.1 10.2 10.3 10.4 10.5 13.0. The high
    # gap 2.5 beats the low gap 10.0? No: low gap is larger, so the
    # low end is tested with r11 spread 10.5-0.0=10.5, Q=10/10.5.
    values = [D("0.0"), D("10.0"), D("10.1"), D("10.2")]
    values += [D("10.3"), D("10.4"), D("10.5"), D("13.0")]
    result = dixon_test(values)
    assert result.variant == "r11"
    assert result.suspect == D("0.0")
    assert result.critical == D("0.608")
    assert result.is_outlier


def test_r11_high_end_uses_trimmed_range() -> None:
    # n=9: high gap 2.0, r11 spread excludes the low extreme:
    # 12.4-10.1=2.3, Q=2/2.3=0.8696 > 0.564. With the full range
    # (12.4-9.0=3.4) Q would be 0.588, still flagged but weaker;
    # the exact statistic pins the variant arithmetic.
    values = [D("9.0"), D("10.1"), D("10.2"), D("10.3"), D("10.4")]
    values += [D("10.4"), D("10.4"), D("10.4"), D("12.4")]
    result = dixon_test(values)
    assert result.variant == "r11"
    assert result.suspect == D("12.4")
    assert result.statistic == D("2.0") / D("2.3")
    assert result.is_outlier


def test_untabulated_and_degenerate_refused() -> None:
    with pytest.raises(ValidationError, match="tabulated"):
        dixon_test([D(1), D(2)])
    with pytest.raises(ValidationError, match="tabulated"):
        dixon_test([D(index) for index in range(11)])
    with pytest.raises(ValidationError, match="identical"):
        dixon_test([D(5), D(5), D(5)])
