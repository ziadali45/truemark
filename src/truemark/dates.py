"""Calendar dates: strict ISO parsing and month arithmetic for due dates."""

import calendar
from datetime import date

from truemark.errors import ValidationError


def parse_date(field: str, value: str) -> date:
    text = value.strip()
    try:
        parsed = date.fromisoformat(text)
    except ValueError:
        raise ValidationError(f"{field} must be an ISO date (YYYY-MM-DD), got {value!r}") from None
    if parsed.isoformat() != text:
        raise ValidationError(f"{field} must be an ISO date (YYYY-MM-DD), got {value!r}")
    return parsed


def optional_date(field: str, value: str | None) -> date | None:
    if value is None or not value.strip():
        return None
    return parse_date(field, value)


def add_months(start: date, months: int) -> date:
    """Add calendar months, clamping the day to the target month's length.

    Calibration intervals are stated in months, so 31 Jan + 1 month is
    28/29 Feb rather than a fixed 30-day offset.
    """
    if months < 0:
        raise ValidationError(f"months must not be negative, got {months}")
    month_index = start.month - 1 + months
    year = start.year + month_index // 12
    month = month_index % 12 + 1
    day = min(start.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


def days_between(start: date, end: date) -> int:
    return (end - start).days
