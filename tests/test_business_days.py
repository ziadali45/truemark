"""Business-day arithmetic with holidays."""

from datetime import date

import pytest

from truemark.business_days import (
    add_business_days,
    business_days_between,
    is_business_day,
    next_business_day,
    promise_date,
)
from truemark.errors import ValidationError

FRIDAY = date(2026, 12, 25)  # a Friday
HOLIDAYS = frozenset({date(2026, 12, 28)})


def test_weekend_and_holiday_handling() -> None:
    assert FRIDAY.weekday() == 4
    assert is_business_day(FRIDAY)
    assert not is_business_day(date(2026, 12, 26))
    assert not is_business_day(date(2026, 12, 28), HOLIDAYS)
    assert next_business_day(FRIDAY) == date(2026, 12, 28)
    assert next_business_day(FRIDAY, HOLIDAYS) == date(2026, 12, 29)
    assert add_business_days(FRIDAY, 5) == date(2027, 1, 1)
    assert add_business_days(date(2027, 1, 1), -5) == FRIDAY
    assert business_days_between(FRIDAY, date(2027, 1, 1)) == 5
    assert business_days_between(date(2027, 1, 1), FRIDAY) == -5
    assert promise_date(FRIDAY, 3, HOLIDAYS) == date(2026, 12, 31)
    with pytest.raises(ValidationError, match="turnaround"):
        promise_date(FRIDAY, -1)
