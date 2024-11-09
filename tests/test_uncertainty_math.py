"""Uncertainty components: divisors, contributions, reported rounding."""

from decimal import Decimal

import pytest

from truemark.errors import ValidationError
from truemark.uncertainty import (
    BudgetComponent,
    ComponentKind,
    Distribution,
    compute_budget,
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


def test_combined_is_root_sum_square() -> None:
    result = compute_budget([component(estimate="0.03"), component("reference", "0.04")])
    assert result.combined == Decimal("0.05")
    assert result.expanded == Decimal("0.10")
    assert result.expanded_reported == Decimal("0.10")
    shares = [result.variance_share(c) for c in result.components]
    assert shares == [Decimal("0.36"), Decimal("0.64")]


def test_coverage_factor_scales_expanded_only() -> None:
    result = compute_budget([component(estimate="0.05")], coverage_factor=Decimal("1.96"))
    assert result.combined == Decimal("0.05")
    assert result.expanded == Decimal("0.098")
    assert result.expanded_reported == Decimal("0.098")


def test_effective_degrees_of_freedom_welch_satterthwaite() -> None:
    result = compute_budget(
        [
            component(estimate="0.03", degrees_of_freedom=9),
            component("reference", "0.04", degrees_of_freedom=50),
        ]
    )
    # u_c^4 / (0.03^4/9 + 0.04^4/50) = 6.25e-6 / 1.412e-7 = 44.26...
    assert result.effective_degrees_of_freedom is not None
    assert abs(result.effective_degrees_of_freedom - Decimal("44.26")) < Decimal("0.01")
    unknown = compute_budget(
        [component(estimate="0.03", degrees_of_freedom=9), component("reference", "0.04")]
    )
    assert unknown.effective_degrees_of_freedom is None


def test_empty_budget_and_bad_inputs_refuse() -> None:
    with pytest.raises(ValidationError, match="at least one"):
        compute_budget([])
    with pytest.raises(ValidationError, match="coverage factor"):
        compute_budget([component()], coverage_factor=Decimal(0))
    with pytest.raises(ValidationError, match="unique"):
        compute_budget([component(), component()])
    with pytest.raises(ValidationError, match="estimate"):
        compute_budget([component(estimate="-1")])
    with pytest.raises(ValidationError, match="sensitivity"):
        compute_budget([component(sensitivity=Decimal(0))])
    with pytest.raises(ValidationError, match="degrees_of_freedom"):
        compute_budget([component(degrees_of_freedom=0)])
    with pytest.raises(ValidationError, match="blank"):
        compute_budget([component(name="  ")])
