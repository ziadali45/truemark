from datetime import date

from truemark.records import row_day, row_int, row_optional_day, row_optional_int, row_text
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
