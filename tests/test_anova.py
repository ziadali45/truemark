"""One-way ANOVA against hand-computed sums of squares."""

from decimal import Decimal

import pytest

from truemark.anova import homogeneity_ok, one_way_anova
from truemark.errors import ValidationError

D = Decimal


def test_anova_known_groups() -> None:
    # Means 2, 5, 8; grand mean 5. SS_between = 3*9 + 0 + 3*9 = 54.
    # Each group contributes (1+0+1) = 2 within, so SS_within = 6.
    result = one_way_anova([[D(1), D(2), D(3)], [D(4), D(5), D(6)], [D(7), D(8), D(9)]])
    assert result.groups == 3
    assert result.observations == 9
    assert result.grand_mean == D(5)
    assert result.ss_between == D(54)
    assert result.ss_within == D(6)
    assert result.df_between == 2
    assert result.df_within == 6
    assert result.ms_between == D(27)
    assert result.ms_within == D(1)
    assert result.f_ratio == D(27)
    assert result.within_sd == D(1)
    # (27 - 1) / 3 = 26/3 variance between units.
    assert result.between_sd == (D(26) / D(3)).sqrt()
    assert not homogeneity_ok(result, max_between_fraction=D("0.3"))


def test_anova_identical_groups_have_no_between_variance() -> None:
    result = one_way_anova([[D(1), D(3)], [D(1), D(3)], [D(1), D(3)]])
    assert result.ss_between == D(0)
    assert result.f_ratio == D(0)
    assert result.between_sd == D(0)
    assert homogeneity_ok(result, max_between_fraction=D("0.3"))


def test_anova_unequal_group_sizes() -> None:
    result = one_way_anova([[D(10), D(12)], [D(20), D(22), D(24), D(26)]])
    assert result.observations == 6
    assert result.grand_mean == D(19)
    assert result.df_within == 4
    assert result.f_ratio > D(10)


def test_anova_refuses_degenerate_input() -> None:
    with pytest.raises(ValidationError, match="at least two groups"):
        one_way_anova([[D(1), D(2)]])
    with pytest.raises(ValidationError, match="at least two observations"):
        one_way_anova([[D(1)], [D(2), D(3)]])
    with pytest.raises(ValidationError, match="zero"):
        one_way_anova([[D(1), D(1)], [D(2), D(2)]])
    result = one_way_anova([[D(1), D(3)], [D(1), D(3)]])
    with pytest.raises(ValidationError, match="negative"):
        homogeneity_ok(result, max_between_fraction=D("-0.1"))
