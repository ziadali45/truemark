"""Input validation shared by every domain creator.

Nothing here silently clamps, defaults or skips: invalid input raises
``ValidationError`` with a message naming the field.
"""

import re
from decimal import Decimal, InvalidOperation

from truemark.errors import ValidationError

_CODE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def require_actor(actor: str) -> str:
    """Every mutation needs a non-blank actor for the audit trail."""
    cleaned = actor.strip()
    if not cleaned:
        raise ValidationError("actor is required and must not be blank")
    if len(cleaned) > 80:
        raise ValidationError("actor must be at most 80 characters")
    return cleaned


def require_text(field: str, value: str, *, max_length: int = 200) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise ValidationError(f"{field} is required and must not be blank")
    if len(cleaned) > max_length:
        raise ValidationError(f"{field} must be at most {max_length} characters")
    return cleaned


def optional_text(field: str, value: str | None, *, max_length: int = 500) -> str:
    if value is None:
        return ""
    cleaned = value.strip()
    if len(cleaned) > max_length:
        raise ValidationError(f"{field} must be at most {max_length} characters")
    return cleaned


def require_code(field: str, value: str) -> str:
    cleaned = require_text(field, value, max_length=64)
    if not _CODE_RE.match(cleaned):
        raise ValidationError(
            f"{field} must start alphanumeric and contain only letters, digits, '.', '_' or '-'"
        )
    return cleaned


def optional_email(value: str | None) -> str:
    if value is None or not value.strip():
        return ""
    cleaned = value.strip()
    if not _EMAIL_RE.match(cleaned):
        raise ValidationError(f"email is not a valid address: {cleaned!r}")
    return cleaned


def require_positive_int(field: str, value: int, *, maximum: int | None = None) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValidationError(f"{field} must be an integer")
    if value <= 0:
        raise ValidationError(f"{field} must be positive, got {value}")
    if maximum is not None and value > maximum:
        raise ValidationError(f"{field} must be at most {maximum}, got {value}")
    return value


def require_non_negative_int(field: str, value: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValidationError(f"{field} must be an integer")
    if value < 0:
        raise ValidationError(f"{field} must not be negative, got {value}")
    return value


def parse_decimal(field: str, value: str) -> Decimal:
    """Parse a measurement quantity exactly; refuse NaN/infinity/junk."""
    text = value.strip()
    if not text:
        raise ValidationError(f"{field} is required")
    try:
        number = Decimal(text)
    except InvalidOperation:
        raise ValidationError(f"{field} is not a valid number: {value!r}") from None
    if not number.is_finite():
        raise ValidationError(f"{field} must be finite, got {value!r}")
    return number


def decimal_text(value: Decimal) -> str:
    """Canonical storage text for a Decimal (no exponent surprises)."""
    return format(value.normalize(), "f") if value != 0 else "0"
