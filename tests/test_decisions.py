from decimal import Decimal

import pytest

from truemark.decisions import (
    DecisionRule,
    decide,
    decide_point,
    overall_decision,
    parse_decision_rule,
)
from truemark.errors import ValidationError
from truemark.specs import Decision, MeasurementPoint


def _decide(measured: str, uncertainty: str = "0.1") -> Decision:
    return decide(
        nominal=Decimal("10"),
        tolerance_plus=Decimal("0.5"),
        tolerance_minus=Decimal("0.5"),
        uncertainty=Decimal(uncertainty),
        measured=Decimal(measured),
    ).decision


def test_clear_pass_and_fail() -> None:
    assert _decide("10.2") is Decision.PASS
    assert _decide("9.6") is Decision.PASS
    assert _decide("11") is Decision.FAIL
    assert _decide("9") is Decision.FAIL


def test_guard_band_makes_borderline_indeterminate() -> None:
    # Reading inside tolerance but uncertainty interval crosses the limit.
    assert _decide("10.45") is Decision.INDETERMINATE
    # Reading outside tolerance but interval still reaches inside.
    assert _decide("10.55") is Decision.INDETERMINATE
    # Exactly at the guard-banded acceptance limit still passes.
    assert _decide("10.4") is Decision.PASS
    assert _decide("9.6") is Decision.PASS


def test_zero_uncertainty_is_plain_tolerance_check() -> None:
    assert _decide("10.5", "0") is Decision.PASS
    assert _decide("10.51", "0") is Decision.FAIL


def test_error_limits_and_margin() -> None:
    result = decide(
        nominal=Decimal("10"),
        tolerance_plus=Decimal("0.5"),
        tolerance_minus=Decimal("0.2"),
        uncertainty=Decimal("0.05"),
        measured=Decimal("10.3"),
    )
    assert result.error == Decimal("0.3")
    assert result.lower_limit == Decimal("9.8")
    assert result.upper_limit == Decimal("10.5")
    assert result.margin == Decimal("0.2")


def test_invalid_tolerance_or_uncertainty() -> None:
    with pytest.raises(ValidationError):
        decide(
            nominal=Decimal("10"),
            tolerance_plus=Decimal("0"),
            tolerance_minus=Decimal("0.5"),
            uncertainty=Decimal("0"),
            measured=Decimal("10"),
        )
    with pytest.raises(ValidationError):
        _decide("10", "-0.1")


def _point(as_found: str | None, as_left: str | None) -> MeasurementPoint:
    return MeasurementPoint(
        id=1,
        job_id=1,
        label="P1",
        nominal=Decimal("10"),
        unit="mm",
        tolerance_plus=Decimal("0.5"),
        tolerance_minus=Decimal("0.5"),
        uncertainty=Decimal("0.1"),
        as_found=Decimal(as_found) if as_found else None,
        as_left=Decimal(as_left) if as_left else None,
    )


def test_overall_decision_rules() -> None:
    assert overall_decision([]) is Decision.INDETERMINATE
    assert overall_decision([_point("11", "10.1")]) is Decision.PASS
    assert overall_decision([_point("10.1", "11")]) is Decision.FAIL
    assert overall_decision([_point("10.45", None)]) is Decision.INDETERMINATE
    assert overall_decision([_point(None, None)]) is Decision.INDETERMINATE
    assert overall_decision([_point("10.1", None), _point("9.9", None)]) is Decision.PASS


def test_decide_point_phase_validation() -> None:
    assert decide_point(_point(None, None), phase="as_found") is None
    with pytest.raises(ValidationError):
        decide_point(_point("10", None), phase="during")


def test_simple_acceptance_ignores_uncertainty_interval() -> None:
    def simple(measured: str) -> Decision:
        return decide(
            nominal=Decimal("10"),
            tolerance_plus=Decimal("0.5"),
            tolerance_minus=Decimal("0.5"),
            uncertainty=Decimal("0.4"),
            measured=Decimal(measured),
            rule=DecisionRule.SIMPLE,
        ).decision

    # Borderline readings that are indeterminate guard-banded decide
    # plainly under simple acceptance, limits inclusive.
    assert simple("10.5") is Decision.PASS
    assert simple("9.5") is Decision.PASS
    assert simple("10.51") is Decision.FAIL
    assert simple("9.49") is Decision.FAIL
    assert _decide("10.45", "0.4") is Decision.INDETERMINATE


def test_overall_decision_under_simple_rule() -> None:
    borderline = _point("10.45", None)
    assert overall_decision([borderline]) is Decision.INDETERMINATE
    assert overall_decision([borderline], rule=DecisionRule.SIMPLE) is Decision.PASS
    assert overall_decision([_point(None, None)], rule=DecisionRule.SIMPLE) is (
        Decision.INDETERMINATE
    )
    assert overall_decision([], rule=DecisionRule.SIMPLE) is Decision.INDETERMINATE


def test_parse_decision_rule() -> None:
    assert parse_decision_rule(" Guard_Band ") is DecisionRule.GUARD_BAND
    assert parse_decision_rule("simple") is DecisionRule.SIMPLE
    with pytest.raises(ValidationError, match="decision rule"):
        parse_decision_rule("strict")
