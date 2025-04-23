from datetime import date
from decimal import Decimal

import pytest

from truemark.dates import add_months, days_between, parse_date
from truemark.errors import ValidationError
from truemark.validation import (
    decimal_text,
    optional_choice,
    optional_email,
    parse_decimal,
    require_actor,
    require_choice,
    require_code,
    require_positive_int,
)


def test_parse_date_strict() -> None:
    assert parse_date("due", "2026-12-25") == date(2026, 12, 25)
    for bad in ["25/12/2026", "2026-2-5", "2026-13-01", "tomorrow", ""]:
        with pytest.raises(ValidationError):
            parse_date("due", bad)


def test_add_months_clamps_day() -> None:
    assert add_months(date(2026, 1, 31), 1) == date(2026, 2, 28)
    assert add_months(date(2024, 1, 31), 1) == date(2024, 2, 29)
    assert add_months(date(2026, 12, 25), 12) == date(2027, 12, 25)
    assert add_months(date(2026, 6, 15), 6) == date(2026, 12, 15)
    with pytest.raises(ValidationError):
        add_months(date(2026, 1, 1), -1)


def test_days_between() -> None:
    assert days_between(date(2026, 1, 1), date(2026, 1, 31)) == 30
    assert days_between(date(2026, 1, 31), date(2026, 1, 1)) == -30


def test_actor_required() -> None:
    assert require_actor("  alice ") == "alice"
    with pytest.raises(ValidationError, match="actor is required"):
        require_actor("   ")


def test_code_and_email_rules() -> None:
    assert require_code("code", "ACME-01") == "ACME-01"
    for bad in ["-ACME", "AC ME", ""]:
        with pytest.raises(ValidationError):
            require_code("code", bad)
    assert optional_email(None) == ""
    assert optional_email("lab@example.com") == "lab@example.com"
    with pytest.raises(ValidationError):
        optional_email("not-an-email")


def test_decimal_parsing_and_text() -> None:
    assert parse_decimal("nominal", "10.500") == Decimal("10.5")
    assert decimal_text(Decimal("10.500")) == "10.5"
    assert decimal_text(Decimal("0.00")) == "0"
    for bad in ["NaN", "inf", "1,5", ""]:
        with pytest.raises(ValidationError):
            parse_decimal("nominal", bad)


def test_choice_validation() -> None:
    assert require_choice("channel", "email", ("email", "phone")) == "email"
    assert optional_choice("channel", None, ("email", "phone")) is None
    assert optional_choice("channel", "phone", ("email", "phone")) == "phone"
    with pytest.raises(ValidationError, match="channel must be one of: email, phone"):
        require_choice("channel", "fax", ("email", "phone"))
    with pytest.raises(ValidationError, match="channel must be one of"):
        optional_choice("channel", "fax", ("email", "phone"))


def test_positive_int() -> None:
    assert require_positive_int("interval", 12, maximum=120) == 12
    with pytest.raises(ValidationError):
        require_positive_int("interval", 0)
    with pytest.raises(ValidationError):
        require_positive_int("interval", 121, maximum=120)
