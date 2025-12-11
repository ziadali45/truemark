"""Shared input validation: exact boundaries, no silent clamping."""

from decimal import Decimal

import pytest

from truemark.errors import ValidationError
from truemark.validation import (
    decimal_text,
    optional_email,
    optional_text,
    page_clause,
    parse_decimal,
    parse_non_negative_decimal,
    parse_point_spec,
    parse_positive_decimal,
    require_actor,
    require_code,
    require_non_negative_int,
    require_positive_int,
    require_text,
)


def test_page_clause_boundaries() -> None:
    assert page_clause(None, 0) == ("", ())
    assert page_clause(None, 25) == (" LIMIT -1 OFFSET ?", (25,))
    assert page_clause(1, 0) == (" LIMIT ? OFFSET ?", (1, 0))
    assert page_clause(500, 499) == (" LIMIT ? OFFSET ?", (500, 499))
    with pytest.raises(ValidationError, match="offset must not be negative"):
        page_clause(10, -1)
    with pytest.raises(ValidationError, match="limit must be between 1 and 500"):
        page_clause(0, 0)
    with pytest.raises(ValidationError, match="limit must be between 1 and 500"):
        page_clause(501, 0)
    with pytest.raises(ValidationError):
        page_clause(True, 0)  # type: ignore[arg-type]
    with pytest.raises(ValidationError):
        page_clause(10, False)  # type: ignore[arg-type]


def test_actor_and_text_rules() -> None:
    assert require_actor("  alice  ") == "alice"
    assert require_actor("x" * 80) == "x" * 80
    with pytest.raises(ValidationError, match="actor is required"):
        require_actor("   ")
    with pytest.raises(ValidationError, match="at most 80"):
        require_actor("x" * 81)
    assert require_text("title", "  Caliper SOP ") == "Caliper SOP"
    with pytest.raises(ValidationError, match="title is required"):
        require_text("title", "")
    with pytest.raises(ValidationError, match="title must be at most 5"):
        require_text("title", "123456", max_length=5)
    assert optional_text("note", None) == ""
    assert optional_text("note", "  padded  ") == "padded"
    with pytest.raises(ValidationError, match="note must be at most 3"):
        optional_text("note", "four", max_length=3)


def test_code_and_email_shapes() -> None:
    assert require_code("code", "SOP-CAL_01.v2") == "SOP-CAL_01.v2"
    assert require_code("code", "A" * 64) == "A" * 64
    for bad in ("-leading-dash", "has space", "slash/code", "bang!", "A" * 65):
        with pytest.raises(ValidationError):
            require_code("code", bad)
    assert optional_email(None) == ""
    assert optional_email("  ") == ""
    assert optional_email(" lab@example.com ") == "lab@example.com"
    for bad in ("no-at-sign", "a@b", "a b@c.com", "@example.com"):
        with pytest.raises(ValidationError, match="not a valid address"):
            optional_email(bad)


def test_integer_rules() -> None:
    assert require_positive_int("level", 1) == 1
    assert require_positive_int("level", 5, maximum=5) == 5
    with pytest.raises(ValidationError, match="level must be positive"):
        require_positive_int("level", 0)
    with pytest.raises(ValidationError, match="level must be at most 5"):
        require_positive_int("level", 6, maximum=5)
    with pytest.raises(ValidationError, match="level must be an integer"):
        require_positive_int("level", True)
    assert require_non_negative_int("count", 0) == 0
    with pytest.raises(ValidationError, match="count must not be negative"):
        require_non_negative_int("count", -1)
    with pytest.raises(ValidationError, match="count must be an integer"):
        require_non_negative_int("count", False)


def test_decimal_parsing_is_exact_and_finite() -> None:
    assert parse_decimal("nominal", " 10.100 ") == Decimal("10.100")
    assert parse_decimal("nominal", "-0.001") == Decimal("-0.001")
    assert parse_decimal("nominal", "1e3") == Decimal("1000")
    for bad in ("", "abc", "1,5", "NaN", "Infinity", "-Infinity"):
        with pytest.raises(ValidationError):
            parse_decimal("nominal", bad)
    assert parse_positive_decimal("tol", "0.1") == Decimal("0.1")
    with pytest.raises(ValidationError, match="tol must be positive"):
        parse_positive_decimal("tol", "0")
    assert parse_non_negative_decimal("unc", "0") == Decimal("0")
    with pytest.raises(ValidationError, match="unc must not be negative"):
        parse_non_negative_decimal("unc", "-0.1")


def test_point_spec_and_decimal_text() -> None:
    spec = parse_point_spec(
        label="10 mm",
        nominal="10",
        unit="mm",
        tolerance_plus="0.10",
        tolerance_minus="0.1",
        uncertainty="0.010",
    )
    assert spec.storage_fields() == {
        "label": "10 mm",
        "nominal": "10",
        "unit": "mm",
        "tolerance_plus": "0.1",
        "tolerance_minus": "0.1",
        "uncertainty": "0.01",
    }
    assert decimal_text(Decimal("0.000")) == "0"
    assert decimal_text(Decimal("100.0")) == "100"
    assert decimal_text(Decimal("0.0010")) == "0.001"
    assert decimal_text(Decimal("-2.50")) == "-2.5"
    with pytest.raises(ValidationError, match="tolerance_plus must be positive"):
        parse_point_spec(
            label="x",
            nominal="1",
            unit="mm",
            tolerance_plus="0",
            tolerance_minus="0.1",
            uncertainty="0.01",
        )
    with pytest.raises(ValidationError, match="uncertainty must not be negative"):
        parse_point_spec(
            label="x",
            nominal="1",
            unit="mm",
            tolerance_plus="0.1",
            tolerance_minus="0.1",
            uncertainty="-0.01",
        )
