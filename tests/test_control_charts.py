"""Shewhart control limits and signal rules."""

from decimal import Decimal

import pytest

from truemark.control_charts import chart_summary, control_limits, evaluate_series
from truemark.errors import ValidationError

BASELINE = [Decimal(v) for v in ("10.0", "10.2", "9.8", "10.1", "9.9", "10.0", "10.1", "9.9")]


def test_limits_from_baseline() -> None:
    limits = control_limits(BASELINE)
    assert limits.centre == Decimal("10")
    assert limits.baseline_points == 8
    assert limits.upper_action > limits.upper_warning > limits.centre
    assert limits.lower_action < limits.lower_warning < limits.centre
    with pytest.raises(ValidationError, match="at least 5"):
        control_limits(BASELINE[:3])
    with pytest.raises(ValidationError, match="zero variation"):
        control_limits([Decimal("10")] * 6)


def test_signal_rules() -> None:
    limits = control_limits(BASELINE)
    calm = [Decimal("10.0"), Decimal("10.1"), Decimal("9.9"), Decimal("10.0")]
    assert evaluate_series(calm, limits) == []
    spike = [*calm, Decimal("11.0")]
    rules = {signal.rule for signal in evaluate_series(spike, limits)}
    assert "beyond_action" in rules
    run = [Decimal("10.05")] * 8
    run_rules = {signal.rule for signal in evaluate_series(run, limits)}
    assert "run_of_eight" in run_rules
    summary = chart_summary(spike, limits)
    assert summary["in_control"] is False
    assert summary["points"] == 5
