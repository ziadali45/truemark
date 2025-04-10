"""Business-day arithmetic for promises and turnaround.

Calendar promises mislead around weekends and holidays.
These helpers count working days with an explicit holiday
set supplied by the caller, so laboratory closure days are
data, not code.
"""

from datetime import date, timedelta

from truemark.errors import ValidationError

WEEKEND = (5, 6)  # Saturday, Sunday as date.weekday() values


def is_business_day(day: date, holidays: frozenset[date] = frozenset()) -> bool:
    return day.weekday() not in WEEKEND and day not in holidays


def add_business_days(start: date, count: int, holidays: frozenset[date] = frozenset()) -> date:
    """Move ``count`` business days from ``start`` (either direction)."""
    if count == 0:
        return start
    step = 1 if count > 0 else -1
    remaining = abs(count)
    current = start
    while remaining:
        current += timedelta(days=step)
        if is_business_day(current, holidays):
            remaining -= 1
    return current


def business_days_between(start: date, end: date, holidays: frozenset[date] = frozenset()) -> int:
    """Signed business days from ``start`` (exclusive) to ``end``."""
    if end == start:
        return 0
    if end < start:
        return -business_days_between(end, start, holidays)
    total = 0
    current = start
    while current < end:
        current += timedelta(days=1)
        if is_business_day(current, holidays):
            total += 1
    return total


def next_business_day(day: date, holidays: frozenset[date] = frozenset()) -> date:
    return add_business_days(day, 1, holidays)


def promise_date(
    received: date,
    turnaround_business_days: int,
    holidays: frozenset[date] = frozenset(),
) -> date:
    """Promised completion date for a turnaround in business days."""
    if turnaround_business_days < 0:
        raise ValidationError("turnaround must not be negative")
    return add_business_days(received, turnaround_business_days, holidays)
