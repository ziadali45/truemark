import pytest

from truemark.errors import ValidationError
from truemark.money import format_cents, parse_cents, require_cents, sum_cents


@pytest.mark.parametrize(
    ("text", "cents"),
    [("0", 0), ("0.01", 1), ("125.50", 12550), ("10", 1000), (" 7.5 ", 750), ("1000.00", 100000)],
)
def test_parse_cents_exact(text: str, cents: int) -> None:
    assert parse_cents("price", text) == cents


@pytest.mark.parametrize("text", ["10.005", "0.001", "abc", "", "NaN", "Infinity", "-1.00"])
def test_parse_cents_refuses_bad_amounts(text: str) -> None:
    with pytest.raises(ValidationError) as excinfo:
        parse_cents("price", text)
    assert excinfo.value.code == "validation_error"
    assert excinfo.value.exit_code == 2


def test_fractional_cents_message_names_field() -> None:
    with pytest.raises(ValidationError, match="fractional cents"):
        parse_cents("price", "1.234")


def test_format_cents() -> None:
    assert format_cents(0) == "0.00"
    assert format_cents(1) == "0.01"
    assert format_cents(12550) == "125.50"
    assert format_cents(-250) == "-2.50"


def test_require_and_sum_cents() -> None:
    assert require_cents("price", 500) == 500
    assert sum_cents([100, 250, 50]) == 400
    with pytest.raises(ValidationError):
        require_cents("price", -1)
    with pytest.raises(ValidationError):
        sum_cents([100, -5])
