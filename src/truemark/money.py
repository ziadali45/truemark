"""Money as integer minor units (cents), parsed exactly with Decimal.

Amounts are currency-agnostic here; the invoice carries its
currency (EGP by default). Fractional cents are refused rather
than rounded: a price of 10.005 is a data error, not 1000 or
1001 cents.
"""

from decimal import Decimal, InvalidOperation

from truemark.errors import ValidationError


def parse_cents(field: str, value: str) -> int:
    """Parse a dollar amount like ``"125.50"`` into integer cents."""
    text = value.strip()
    if not text:
        raise ValidationError(f"{field} is required")
    try:
        amount = Decimal(text)
    except InvalidOperation:
        raise ValidationError(f"{field} is not a valid amount: {value!r}") from None
    if not amount.is_finite():
        raise ValidationError(f"{field} must be finite, got {value!r}")
    cents = amount * 100
    if cents != cents.to_integral_value():
        raise ValidationError(f"{field} has fractional cents: {value!r}")
    result = int(cents)
    if result < 0:
        raise ValidationError(f"{field} must not be negative, got {value!r}")
    return result


def require_cents(field: str, value: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValidationError(f"{field} must be integer cents")
    if value < 0:
        raise ValidationError(f"{field} must not be negative, got {value}")
    return value


def format_cents(cents: int) -> str:
    sign = "-" if cents < 0 else ""
    absolute = abs(cents)
    return f"{sign}{absolute // 100}.{absolute % 100:02d}"


def sum_cents(values: list[int]) -> int:
    total = 0
    for value in values:
        total += require_cents("amount", value)
    return total
