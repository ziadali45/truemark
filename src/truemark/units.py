"""Exact unit conversion for calibration quantities.

Factors are exact Decimal definitions (the inch is exactly
25.4 mm by international agreement), so conversions never
introduce binary floating-point error into a certificate.
Temperature is affine and handled separately from the purely
multiplicative length, mass, pressure and torque families.
"""

from decimal import Decimal

from truemark.errors import ValidationError

_LENGTH_TO_MM: dict[str, Decimal] = {
    "mm": Decimal(1),
    "cm": Decimal(10),
    "m": Decimal(1000),
    "in": Decimal("25.4"),
    "ft": Decimal("304.8"),
    "um": Decimal("0.001"),
}
_MASS_TO_G: dict[str, Decimal] = {
    "g": Decimal(1),
    "kg": Decimal(1000),
    "mg": Decimal("0.001"),
    "lb": Decimal("453.59237"),
    "oz": Decimal("28.349523125"),
}
_PRESSURE_TO_PA: dict[str, Decimal] = {
    "Pa": Decimal(1),
    "kPa": Decimal(1000),
    "bar": Decimal(100000),
    "psi": Decimal("6894.757293168"),
}
_TORQUE_TO_NM: dict[str, Decimal] = {
    "Nm": Decimal(1),
    "cNm": Decimal("0.01"),
    "lbf_ft": Decimal("1.3558179483314004"),
}
_FAMILIES: tuple[dict[str, Decimal], ...] = (
    _LENGTH_TO_MM,
    _MASS_TO_G,
    _PRESSURE_TO_PA,
    _TORQUE_TO_NM,
)


def _family(unit: str) -> dict[str, Decimal]:
    for family in _FAMILIES:
        if unit in family:
            return family
    raise ValidationError(f"unknown unit: {unit!r}")


def convert(value: Decimal, *, from_unit: str, to_unit: str) -> Decimal:
    """Convert within one multiplicative family, exactly."""
    source = _family(from_unit)
    target = _family(to_unit)
    if source is not target:
        raise ValidationError(
            f"cannot convert from {from_unit!r} to {to_unit!r}: different quantities"
        )
    return value * source[from_unit] / source[to_unit]


def convert_temperature(value: Decimal, *, from_unit: str, to_unit: str) -> Decimal:
    """Convert between Celsius, Fahrenheit and Kelvin."""
    scales = ("C", "F", "K")
    if from_unit not in scales or to_unit not in scales:
        raise ValidationError("temperature units are C, F and K")
    if from_unit == "C":
        celsius = value
    elif from_unit == "F":
        celsius = (value - Decimal(32)) * Decimal(5) / Decimal(9)
    else:
        celsius = value - Decimal("273.15")
    if to_unit == "C":
        return celsius
    if to_unit == "F":
        return celsius * Decimal(9) / Decimal(5) + Decimal(32)
    return celsius + Decimal("273.15")


def known_units() -> list[str]:
    """Every supported multiplicative unit, sorted."""
    return sorted(unit for family in _FAMILIES for unit in family)
