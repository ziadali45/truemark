"""Uncertainty components: divisors, contributions, reported rounding."""

from decimal import Decimal

import pytest

from truemark.errors import ValidationError
from truemark.uncertainty import (
    BudgetComponent,
    ComponentKind,
    Distribution,
    divisor,
    round_up_two_significant,
)


def component(
    name: str = "repeatability",
    estimate: str = "0.03",
    distribution: Distribution = Distribution.NORMAL,
    **kwargs: object,
) -> BudgetComponent:
    return BudgetComponent(
        name=name,
        kind=ComponentKind.TYPE_A,
        distribution=distribution,
        estimate=Decimal(estimate),
        **kwargs,  # type: ignore[arg-type]
    )


def test_divisors_match_gum_distributions() -> None:
    assert divisor(Distribution.NORMAL) == 1
    assert abs(divisor(Distribution.RECTANGULAR) ** 2 - 3) < Decimal("1e-25")
    assert abs(divisor(Distribution.TRIANGULAR) ** 2 - 6) < Decimal("1e-25")
    assert abs(divisor(Distribution.U_SHAPED) ** 2 - 2) < Decimal("1e-25")


def test_standard_uncertainty_divides_half_width() -> None:
    rectangular = component(estimate="0.01732050807568877", distribution=Distribution.RECTANGULAR)
    assert abs(rectangular.standard_uncertainty - Decimal("0.01")) < Decimal("1e-12")
    assert component(estimate="0.03").standard_uncertainty == Decimal("0.03")


def test_contribution_applies_sensitivity() -> None:
    scaled = component(estimate="0.02", sensitivity=Decimal("2.5"))
    assert scaled.contribution == Decimal("0.05")
    assert component(estimate="0.02").contribution == Decimal("0.02")


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("0", "0"),
        ("0.1", "0.10"),
        ("0.101", "0.11"),
        ("0.1099", "0.11"),
        ("1.004", "1.1"),
        ("9.99", "10"),
        ("0.000123", "0.00013"),
        ("1234", "1300"),
    ],
)
def test_round_up_two_significant(value: str, expected: str) -> None:
    assert round_up_two_significant(Decimal(value)) == Decimal(expected)


def test_round_up_refuses_negative() -> None:
    with pytest.raises(ValidationError, match="cannot report"):
        round_up_two_significant(Decimal("-0.1"))
