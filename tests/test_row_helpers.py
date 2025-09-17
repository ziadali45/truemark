from datetime import date

import pytest

from truemark.errors import ValidationError
from truemark.records import (
    _table,
    row_day,
    row_int,
    row_optional_day,
    row_optional_int,
    row_text,
)
from truemark.store import Store


def test_row_helpers_read_typed_values(store: Store) -> None:
    row = store.query_one(
        "SELECT 7 AS ident, 'CAL-9' AS code, '2027-03-04' AS due_on,"
        " NULL AS missing_day, NULL AS missing_count"
    )
    assert row is not None
    assert row_int(row, "ident") == 7
    assert row_text(row, "code") == "CAL-9"
    assert row_day(row, "due_on") == date(2027, 3, 4)
    assert row_optional_day(row, "missing_day") is None
    assert row_optional_day(row, "due_on") == date(2027, 3, 4)
    assert row_optional_int(row, "missing_count") is None
    assert row_optional_int(row, "ident") == 7


def test_row_helpers_preserve_zero_and_empty_text(store: Store) -> None:
    row = store.query_one("SELECT 0 AS zero_count, '' AS blank_code, '2026-01-01' AS epochish")
    assert row is not None
    assert row_int(row, "zero_count") == 0
    assert row_optional_int(row, "zero_count") == 0
    assert row_text(row, "blank_code") == ""
    assert row_day(row, "epochish").year == 2026
    assert row_optional_day(row, "epochish") == date(2026, 1, 1)
    assert row_day(row, "epochish").month == 1
    assert row_day(row, "epochish").day == 1


def test_table_allowlist_matches_live_schema(store: Store) -> None:
    rows = store.query_all(
        "SELECT name FROM sqlite_master WHERE type = 'table'"
        " AND name NOT LIKE 'sqlite_%' AND name <> 'schema_migrations'"
    )
    for row in rows:
        assert _table(str(row["name"])) == str(row["name"])
    with pytest.raises(ValidationError, match="unknown table"):
        _table("customers; DROP TABLE customers")


def test_identifier_allowlist_refuses_sql_text(store: Store) -> None:
    from truemark.records import list_filtered, update_fields, where_clause
    from truemark.specs import Customer

    with pytest.raises(ValidationError, match="unknown column"):
        where_clause([("code = ? OR 1=1 --", "x")])
    with pytest.raises(ValidationError, match="unknown order term"):
        list_filtered(store, Customer, "customers", "id, code", [], "code; DROP TABLE customers")
    with pytest.raises(ValidationError, match="unknown column"):
        update_fields(store, "customers", 1, {"name = 'x' --": "y"})


def test_from_row_converts_each_field_type(store: Store) -> None:
    from decimal import Decimal
    from typing import NamedTuple

    from truemark.records import from_row
    from truemark.specs import Decision

    class Sample(NamedTuple):
        ident: int
        label: str
        active: bool
        due_on: date
        amount: Decimal
        result: Decision
        note: str | None
        ratio: float = 1.5

    row = store.query_one(
        "SELECT 3 AS ident, 'x' AS label, 1 AS active, '2027-01-02' AS due_on,"
        " '12.30' AS amount, 'pass' AS result, NULL AS note"
    )
    assert row is not None
    sample = from_row(Sample, row)
    assert sample == Sample(
        ident=3,
        label="x",
        active=True,
        due_on=date(2027, 1, 2),
        amount=Decimal("12.30"),
        result=Decision.PASS,
        note=None,
    )
    assert sample.ratio == 1.5  # absent column falls back to the default
