"""Input validation shared by every domain creator.

Nothing here silently clamps, defaults or skips: invalid input raises
``ValidationError`` with a message naming the field.
"""

import re
from decimal import Decimal, InvalidOperation
from enum import Enum
from typing import NamedTuple, TypeVar

from truemark.errors import ValidationError

EnumT = TypeVar("EnumT", bound=Enum)
MAX_PAGE_SIZE = 500


def page_clause(limit: int | None, offset: int) -> tuple[str, tuple[int, ...]]:
    """Validated LIMIT/OFFSET fragment for list queries.

    ``limit=None`` means no page size (the historical behaviour for
    internal callers); an offset without a limit still pages from that
    offset. Values are bound parameters, never interpolated.
    """
    if isinstance(offset, bool) or offset < 0:
        raise ValidationError(f"offset must not be negative, got {offset}")
    if limit is None:
        return (" LIMIT -1 OFFSET ?", (offset,)) if offset else ("", ())
    if isinstance(limit, bool) or not 1 <= limit <= MAX_PAGE_SIZE:
        raise ValidationError(f"limit must be between 1 and {MAX_PAGE_SIZE}, got {limit}")
    return " LIMIT ? OFFSET ?", (limit, offset)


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


def require_choice(field: str, value: str, allowed: tuple[str, ...]) -> str:
    """A value from a closed set, refused loudly with the choices named."""
    if value not in allowed:
        raise ValidationError(f"{field} must be one of: {', '.join(allowed)}; got {value!r}")
    return value


def parse_enum(field: str, enum_type: type[EnumT], value: str) -> EnumT:
    """Parse a string-valued enum member, naming the choices on refusal.

    Every status/severity/rule parser in the codebase shares this
    shape; keeping it here means the error wording cannot drift
    between modules. Matching ignores surrounding space and case.
    """
    try:
        return enum_type(value.strip().lower())
    except ValueError:
        names = ", ".join(str(member.value) for member in enum_type)
        raise ValidationError(f"{field} must be one of: {names}; got {value!r}") from None


def optional_choice(field: str, value: str | None, allowed: tuple[str, ...]) -> str | None:
    """require_choice for filters: None passes through, junk is refused."""
    if value is None:
        return None
    return require_choice(field, value, allowed)


def optional_email(value: str | None) -> str:
    if value is None or not value.strip():
        return ""
    cleaned = value.strip()
    if not _EMAIL_RE.match(cleaned):
        raise ValidationError(f"email is not a valid address: {cleaned!r}")
    return cleaned


def _require_int(field: str, value: int, *, minimum: int, wording: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValidationError(f"{field} must be an integer")
    if value < minimum:
        raise ValidationError(f"{field} {wording}, got {value}")
    return value


def require_positive_int(field: str, value: int, *, maximum: int | None = None) -> int:
    value = _require_int(field, value, minimum=1, wording="must be positive")
    if maximum is not None and value > maximum:
        raise ValidationError(f"{field} must be at most {maximum}, got {value}")
    return value


def require_non_negative_int(field: str, value: int) -> int:
    return _require_int(field, value, minimum=0, wording="must not be negative")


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


def _parse_bounded_decimal(field: str, value: str, *, strict: bool) -> Decimal:
    number = parse_decimal(field, value)
    if number < 0 or (strict and number == 0):
        wording = "must be positive" if strict else "must not be negative"
        raise ValidationError(f"{field} {wording}, got {value!r}")
    return number


def parse_positive_decimal(field: str, value: str) -> Decimal:
    return _parse_bounded_decimal(field, value, strict=True)


def parse_non_negative_decimal(field: str, value: str) -> Decimal:
    return _parse_bounded_decimal(field, value, strict=False)


class PointSpec(NamedTuple):
    """Validated measurement-point quantities, shared by jobs and templates."""

    label: str
    nominal: Decimal
    unit: str
    tolerance_plus: Decimal
    tolerance_minus: Decimal
    uncertainty: Decimal

    def storage_fields(self) -> dict[str, str]:
        """Column-ready values keyed by column name, for insert_fields."""
        return {
            "label": self.label,
            "nominal": decimal_text(self.nominal),
            "unit": self.unit,
            "tolerance_plus": decimal_text(self.tolerance_plus),
            "tolerance_minus": decimal_text(self.tolerance_minus),
            "uncertainty": decimal_text(self.uncertainty),
        }


class RawPointSpec(NamedTuple):
    """Unvalidated point quantities as presented, before parsing."""

    label: str
    nominal: str
    unit: str
    tolerance_plus: str
    tolerance_minus: str
    uncertainty: str

    def parse(self) -> PointSpec:
        """Validate every field, refusing the first unusable one."""
        return PointSpec(
            label=require_text("label", self.label, max_length=64),
            nominal=parse_decimal("nominal", self.nominal),
            unit=require_text("unit", self.unit, max_length=32),
            tolerance_plus=parse_positive_decimal("tolerance_plus", self.tolerance_plus),
            tolerance_minus=parse_positive_decimal("tolerance_minus", self.tolerance_minus),
            uncertainty=parse_non_negative_decimal("uncertainty", self.uncertainty),
        )


def parse_point_spec(
    *,
    label: str,
    nominal: str,
    unit: str,
    tolerance_plus: str,
    tolerance_minus: str,
    uncertainty: str,
) -> PointSpec:
    return RawPointSpec(label, nominal, unit, tolerance_plus, tolerance_minus, uncertainty).parse()


def decimal_text(value: Decimal) -> str:
    """Canonical storage text for a Decimal (no exponent surprises)."""
    return format(value.normalize(), "f") if value != 0 else "0"
