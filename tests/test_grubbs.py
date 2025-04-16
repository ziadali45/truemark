"""Grubbs outlier test against known samples."""

from decimal import Decimal

import pytest

from truemark.errors import ValidationError
from truemark.grubbs import grubbs_test, without_outlier

D = Decimal


def test_clear_outlier_flagged() -> None:
    values = [D("10.0"), D("10.1"), D("9.9"), D("10.2"), D("9.8"), D("14.5")]
    result = grubbs_test(values)
    assert result.suspect == D("14.5")
    assert result.critical == D("1.887")
    assert result.is_outlier
    remaining, _ = without_outlier(values)
    assert remaining == values[:5]


def test_honest_scatter_not_flagged() -> None:
    values = [D("10.0"), D("10.4"), D("9.6"), D("10.2"), D("9.8")]
    result = grubbs_test(values)
    assert not result.is_outlier
    remaining, _ = without_outlier(values)
    assert remaining == values


def test_low_outlier_flagged() -> None:
    values = [D("50"), D("51"), D("49"), D("50"), D("51"), D("50"), D("30")]
    result = grubbs_test(values)
    assert result.suspect == D("30")
    assert result.is_outlier


def test_untabulated_and_degenerate_refused() -> None:
    with pytest.raises(ValidationError, match="tabulated"):
        grubbs_test([D(1), D(2)])
    with pytest.raises(ValidationError, match="identical"):
        grubbs_test([D(5), D(5), D(5), D(5)])
    with pytest.raises(ValidationError, match="tabulated"):
        grubbs_test([D(index) for index in range(21)])
