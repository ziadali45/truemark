"""Exact unit conversion."""

from decimal import Decimal

import pytest

from truemark.errors import ValidationError
from truemark.units import convert, convert_temperature, known_units


def test_exact_conversions() -> None:
    assert convert(Decimal(1), from_unit="in", to_unit="mm") == Decimal("25.4")
    assert convert(Decimal("2.54"), from_unit="cm", to_unit="in") == Decimal(1)
    assert convert(Decimal(1), from_unit="lb", to_unit="g") == Decimal("453.59237")
    assert convert(Decimal(1), from_unit="bar", to_unit="kPa") == Decimal(100)
    assert convert(Decimal(100), from_unit="cNm", to_unit="Nm") == Decimal(1)
    assert "psi" in known_units()


def test_temperature_and_refusals() -> None:
    assert convert_temperature(Decimal(100), from_unit="C", to_unit="F") == Decimal(212)
    assert convert_temperature(Decimal(32), from_unit="F", to_unit="C") == Decimal(0)
    assert convert_temperature(Decimal(0), from_unit="C", to_unit="K") == Decimal("273.15")
    with pytest.raises(ValidationError, match="different quantities"):
        convert(Decimal(1), from_unit="mm", to_unit="kg")
    with pytest.raises(ValidationError, match="unknown unit"):
        convert(Decimal(1), from_unit="furlong", to_unit="mm")
