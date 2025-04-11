"""Average-and-range gauge R&R study."""

from decimal import Decimal

import pytest

from truemark.errors import ValidationError
from truemark.gauge_rr import gauge_rr


def _study() -> dict[str, dict[str, list[Decimal]]]:
    return {
        "alice": {
            "P1": [Decimal("10.00"), Decimal("10.02")],
            "P2": [Decimal("20.00"), Decimal("20.02")],
        },
        "bob": {
            "P1": [Decimal("10.01"), Decimal("10.03")],
            "P2": [Decimal("20.01"), Decimal("20.03")],
        },
    }


def test_gauge_study_verdicts() -> None:
    study = gauge_rr(_study(), tolerance=Decimal("2"))
    assert study.equipment_variation > 0
    assert study.gauge_rr >= study.equipment_variation
    assert study.verdict == "acceptable"
    tight = gauge_rr(_study(), tolerance=Decimal("0.05"))
    assert tight.verdict == "unacceptable"
    with pytest.raises(ValidationError, match="two operators"):
        gauge_rr({"alice": _study()["alice"]}, tolerance=Decimal(1))
    with pytest.raises(ValidationError, match="tolerance must be positive"):
        gauge_rr(_study(), tolerance=Decimal(0))
