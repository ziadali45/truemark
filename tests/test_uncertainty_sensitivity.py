"""Sensitivity ranking: shares, dominant set, what-if refusals."""

from decimal import Decimal

import pytest

from truemark import uncertainty as unc
from truemark import uncertainty_sensitivity as sens
from truemark.errors import ValidationError


def _component(name: str, estimate: str) -> unc.BudgetComponent:
    return unc.BudgetComponent(
        name=name,
        kind=unc.ComponentKind.TYPE_B,
        distribution=unc.Distribution.NORMAL,
        estimate=Decimal(estimate),
    )


def _budget() -> unc.BudgetResult:
    # Contributions 3, 4, 0.5: variance 9 + 16 + 0.25 = 25.25.
    return unc.compute_budget(
        [_component("repeatability", "3"), _component("standard", "4"), _component("drift", "0.5")]
    )


def test_ranking_orders_by_variance_share() -> None:
    report = sens.sensitivity_report(_budget())
    assert [row.name for row in report.rows] == ["standard", "repeatability", "drift"]
    assert [row.rank for row in report.rows] == [1, 2, 3]
    total = sum(row.variance_share_pct for row in report.rows)
    assert abs(total - Decimal(100)) < Decimal("0.000001")
    assert report.rows[0].variance_share_pct > Decimal(63)
    assert report.rows[-1].cumulative_share_pct == total


def test_dominant_set_covers_target_with_fewest() -> None:
    report = sens.sensitivity_report(_budget())
    assert report.dominant_names == ("standard", "repeatability")
    assert report.dominant_share_pct >= Decimal(80)
    narrow = sens.sensitivity_report(_budget(), dominant_target_pct=Decimal(50))
    assert narrow.dominant_names == ("standard",)
    full = sens.sensitivity_report(_budget(), dominant_target_pct=Decimal(100))
    assert len(full.dominant_names) == 3


def test_halving_top_component_moves_expanded_most() -> None:
    report = sens.sensitivity_report(_budget())
    by_name = {row.name: row for row in report.rows}
    assert by_name["standard"].expanded_if_halved < by_name["drift"].expanded_if_halved
    assert by_name["drift"].expanded_if_halved < report.expanded
    assert sens.improvement_leverage(_budget(), name="standard") > Decimal(20)
    assert sens.improvement_leverage(_budget(), name="drift") < Decimal(1)


def test_required_shrink_factor_meets_target_exactly() -> None:
    factor = sens.required_shrink_factor(_budget(), name="standard", target_expanded=Decimal(8))
    assert Decimal(0) < factor < Decimal(1)
    shrunk = unc.compute_budget(
        [
            _component("repeatability", "3"),
            _component("standard", str(Decimal(4) * factor)),
            _component("drift", "0.5"),
        ]
    )
    assert abs(shrunk.expanded - Decimal(8)) < Decimal("0.000001")


def test_shrink_factor_is_one_when_target_already_met() -> None:
    assert sens.required_shrink_factor(_budget(), name="drift", target_expanded=Decimal(99)) == 1


def test_unreachable_target_refused() -> None:
    # Others alone give U = 2*sqrt(9.25) > 6, so drift cannot fix it.
    with pytest.raises(ValidationError, match="unreachable"):
        sens.required_shrink_factor(_budget(), name="drift", target_expanded=Decimal(6))


def test_unknown_component_refused() -> None:
    with pytest.raises(ValidationError, match="no component"):
        sens.required_shrink_factor(_budget(), name="ghost", target_expanded=Decimal(8))
    with pytest.raises(ValidationError, match="no component"):
        sens.improvement_leverage(_budget(), name="ghost")


def test_bad_target_and_dominant_pct_refused() -> None:
    with pytest.raises(ValidationError, match="positive"):
        sens.required_shrink_factor(_budget(), name="standard", target_expanded=Decimal(0))
    for bad in (Decimal(0), Decimal(101), Decimal("NaN")):
        with pytest.raises(ValidationError, match="dominant target"):
            sens.sensitivity_report(_budget(), dominant_target_pct=bad)


def test_zero_budget_has_no_ranking() -> None:
    zero = unc.compute_budget([_component("nothing", "0")])
    with pytest.raises(ValidationError, match="zero combined"):
        sens.sensitivity_report(zero)


def test_ties_break_by_name() -> None:
    tied = unc.compute_budget([_component("zeta", "2"), _component("alpha", "2")])
    report = sens.sensitivity_report(tied)
    assert [row.name for row in report.rows] == ["alpha", "zeta"]
    assert abs(report.rows[0].variance_share_pct - Decimal(50)) < Decimal("0.000001")
