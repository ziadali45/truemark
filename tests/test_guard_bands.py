"""Guard-band alpha variants: widths, limits, decisions, refusals."""

from decimal import Decimal
from pathlib import Path

import pytest

from helpers import cli_exit, cli_json
from truemark.errors import ValidationError
from truemark.guard_bands import (
    ALPHA_LEVELS,
    alpha_level,
    compare_point,
    compare_reading,
    decide_at_alpha,
    guard_width,
    parse_alpha,
)
from truemark.specs import Decision, MeasurementPoint


def _decide(measured: str, alpha: str = "0.025", uncertainty: str = "0.1"):
    return decide_at_alpha(
        nominal=Decimal("10"),
        tolerance_plus=Decimal("0.5"),
        tolerance_minus=Decimal("0.5"),
        uncertainty=Decimal(uncertainty),
        measured=Decimal(measured),
        level=alpha_level(Decimal(alpha)),
    )


def test_alpha_catalogue_is_ordered_strictest_last() -> None:
    alphas = [level.alpha for level in ALPHA_LEVELS]
    assert alphas == sorted(alphas, reverse=True)
    widths = [guard_width(Decimal("0.1"), level) for level in ALPHA_LEVELS]
    assert widths == sorted(widths)
    # 2.5% nearly reproduces the stored whole-U guard band.
    assert guard_width(Decimal("0.1"), alpha_level(Decimal("0.025"))) == Decimal("0.098")


def test_parse_alpha_accepts_fraction_and_percent() -> None:
    assert parse_alpha("0.05").z_value == Decimal("1.6449")
    assert parse_alpha(" 5% ").alpha == Decimal("0.05")
    assert parse_alpha("0.1%").alpha == Decimal("0.001")
    for bad in ("0.03", "3%", "0", "-0.05", "soon", "NaN", "%"):
        with pytest.raises(ValidationError):
            parse_alpha(bad)


def test_guard_width_refusals_and_coverage_factor() -> None:
    level = alpha_level(Decimal("0.05"))
    with pytest.raises(ValidationError):
        guard_width(Decimal("-0.1"), level)
    with pytest.raises(ValidationError):
        guard_width(Decimal("0.1"), level, coverage_factor=Decimal("0"))
    wider_k = guard_width(Decimal("0.1"), level, coverage_factor=Decimal("1"))
    assert wider_k == 2 * guard_width(Decimal("0.1"), level)


def test_decision_zones_at_each_alpha() -> None:
    # Acceptance high at 2.5% is 10.5 - 0.098 = 10.402, inclusive.
    assert _decide("10.402").decision is Decision.PASS
    assert _decide("10.41").decision is Decision.INDETERMINATE
    assert _decide("10.55").decision is Decision.INDETERMINATE
    assert _decide("10.60").decision is Decision.FAIL
    # The same borderline reading passes at 10% risk, not at 0.1%.
    assert _decide("10.43", alpha="0.10").decision is Decision.PASS
    assert _decide("10.43", alpha="0.001").decision is Decision.INDETERMINATE
    result = _decide("10.1")
    assert result.acceptance_low == Decimal("9.598")
    assert result.rejection_high == Decimal("10.598")
    assert not result.acceptance_empty


def test_empty_acceptance_interval_is_reported_not_hidden() -> None:
    result = _decide("10", alpha="0.001", uncertainty="0.8")
    assert result.acceptance_empty
    assert result.decision is Decision.INDETERMINATE
    assert _decide("12", alpha="0.001", uncertainty="0.8").decision is Decision.FAIL


def test_specific_risk_falls_as_margin_grows() -> None:
    assert _decide("10").specific_risk_pct < 0.01
    assert 10 < _decide("10.45").specific_risk_pct < 20
    assert _decide("10.8").specific_risk_pct > 99
    assert _decide("10.5", uncertainty="0").specific_risk_pct == 0.0
    assert _decide("10.6", uncertainty="0").specific_risk_pct == 100.0


def test_decide_at_alpha_refuses_bad_tolerance() -> None:
    with pytest.raises(ValidationError):
        decide_at_alpha(
            nominal=Decimal("10"),
            tolerance_plus=Decimal("0"),
            tolerance_minus=Decimal("0.5"),
            uncertainty=Decimal("0.1"),
            measured=Decimal("10"),
            level=alpha_level(Decimal("0.05")),
        )


def test_compare_point_covers_every_level() -> None:
    halves = (Decimal("0.5"), Decimal("0.5"), Decimal("0.1"))
    point = MeasurementPoint(1, 1, "GB1", Decimal("10"), "mm", *halves, None, Decimal("10.43"))
    rows = compare_point(point, measured=Decimal("10.43"))
    assert [row.alpha for row in rows] == [level.alpha for level in ALPHA_LEVELS]
    assert rows[0].decision is Decision.PASS
    assert rows[-1].decision is Decision.INDETERMINATE


def test_compare_reading_without_a_point() -> None:
    rows = compare_reading(
        nominal=Decimal("10"),
        tolerance_plus=Decimal("0.5"),
        tolerance_minus=Decimal("0.5"),
        uncertainty=Decimal("0.1"),
        measured=Decimal("10.43"),
    )
    assert [row.decision for row in rows] == [Decision.PASS] + [Decision.INDETERMINATE] * 4
    with pytest.raises(ValidationError):
        compare_reading(
            nominal=Decimal("10"),
            tolerance_plus=Decimal("0.5"),
            tolerance_minus=Decimal("0.5"),
            uncertainty=Decimal("0.1"),
            measured=Decimal("10.43"),
            alphas=(),
        )


def test_guard_band_calculator_cli_needs_no_database(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    missing = tmp_path / "absent.db"
    argv = (
        "measurement",
        "guard-band",
        "--nominal",
        "10",
        "--tolerance-plus",
        "0.5",
        "--tolerance-minus",
        "0.5",
        "--uncertainty",
        "0.1",
        "--measured",
        "10.43",
    )
    rows = cli_json(missing, capsys, *argv)
    assert [row["decision"] for row in rows] == ["pass"] + ["indeterminate"] * 4
    assert not missing.exists()
    one = cli_json(missing, capsys, *argv, "--alpha", "5%")
    assert len(one) == 1 and one[0]["alpha"] == "0.05"
    assert cli_exit(missing, capsys, *argv, "--alpha", "3%") == 2
    assert cli_exit(missing, capsys, *argv, "--measured", "soon") == 2


def test_alpha_level_width_multiple_and_catalogue_cli(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    multiples = [level.width_multiple_of_expanded for level in ALPHA_LEVELS]
    assert multiples == sorted(multiples)
    assert alpha_level(Decimal("0.025")).width_multiple_of_expanded == Decimal("0.98")
    rows = cli_json(tmp_path / "absent.db", capsys, "measurement", "guard-band-levels")
    assert [row["alpha"] for row in rows] == ["0.1", "0.05", "0.025", "0.01", "0.001"]
    assert rows[2]["width_multiple_of_expanded"] == "0.98"
