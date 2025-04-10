"""Significant-figure reporting of results and uncertainties."""

from decimal import Decimal

import pytest

from truemark.errors import ValidationError
from truemark.significant import (
    format_measurement,
    relative_uncertainty_percent,
    round_result_to_uncertainty,
    round_uncertainty,
)


def test_rounding_rules() -> None:
    assert round_uncertainty(Decimal("0.004567")) == Decimal("0.0046")
    assert round_uncertainty(Decimal("0.004567"), figures=1) == Decimal("0.005")
    assert round_uncertainty(Decimal("12.34")) == Decimal("12")
    assert round_result_to_uncertainty(Decimal("10.0234"), Decimal("0.05")) == Decimal("10.02")
    assert format_measurement(Decimal("10.0234"), Decimal("0.0467"), unit="mm") == (
        "10.023 ± 0.047 mm"
    )
    assert relative_uncertainty_percent(Decimal("200"), Decimal("1")) == Decimal("0.5")
    with pytest.raises(ValidationError, match="positive"):
        round_uncertainty(Decimal(0))
    with pytest.raises(ValidationError, match="figures"):
        round_uncertainty(Decimal("0.1"), figures=3)
