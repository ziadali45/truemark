"""Shared record plumbing for entity modules.

Fetch-or-refuse, unique-code checks and active-flag flips are the same
shape for every entity; they live here once. Table identifiers come from
a closed allowlist (never caller input), values are always bound.
"""

import re
import sqlite3
import types
from collections.abc import Mapping, Sequence
from datetime import date
from decimal import Decimal
from enum import Enum
from functools import cache
from typing import Any, NamedTuple, TypeVar, Union, cast, get_args, get_origin, get_type_hints

from truemark.errors import ConflictError, InvalidTransitionError, NotFoundError, ValidationError
from truemark.schema import MIGRATIONS
from truemark.sql_ident import plain_identifier
from truemark.store import Store
from truemark.validation import page_clause

RecordT = TypeVar("RecordT", bound=NamedTuple)

# The identifier allowlist is derived from the migrations
# themselves, so a new table is usable here the moment its
# migration lands and the list can never drift from the schema.
# Names still never come from caller input: _table() refuses
# anything the schema does not create.
_TABLES = frozenset(
    name
    for _version, _label, sql in MIGRATIONS
    for name in re.findall(r"CREATE TABLE (?:IF NOT EXISTS )?([a-z_]+)", sql)
)


def _table(name: str) -> str:
    if name not in _TABLES:
        raise ValidationError(f"unknown table: {name}")
    return name


def _column(name: str) -> str:
    """One SQL identifier, refused unless it is a plain column name.

    Callers pass internal constants, but the check makes that a
    enforced invariant rather than a convention: nothing with
    punctuation, spaces or keywords can reach SQL text. The shape
    rule itself lives in sql_ident with the other allowlists.
    """
    return plain_identifier(name, label="column")


def _columns(spec: str) -> str:
    return ", ".join(_column(part.strip()) for part in spec.split(","))


def _order(spec: str) -> str:
    terms: list[str] = []
    for part in spec.split(","):
        words = part.strip().split()
        if len(words) == 1:
            terms.append(_column(words[0]))
        elif len(words) == 2 and words[1] in ("ASC", "DESC"):
            terms.append(f"{_column(words[0])} {words[1]}")
        else:
            raise ValidationError(f"unknown order term: {part.strip()}")
    return ", ".join(terms)


def row_text(row: sqlite3.Row, key: str) -> str:
    return str(row[key])


def row_int(row: sqlite3.Row, key: str) -> int:
    return int(row[key])


def row_day(row: sqlite3.Row, key: str) -> date:
    return date.fromisoformat(str(row[key]))


def row_optional_day(row: sqlite3.Row, key: str) -> date | None:
    value = row[key]
    return date.fromisoformat(str(value)) if value is not None else None


def row_optional_int(row: sqlite3.Row, key: str) -> int | None:
    value = row[key]
    return int(value) if value is not None else None


def require_row(store: Store, sql: str, params: Sequence[Any], message: str) -> sqlite3.Row:
    row = store.query_one(sql, params)
    if row is None:
        raise NotFoundError(message)
    return row


def get_record(
    store: Store, record_type: type[RecordT], table: str, columns: str, record_id: int, label: str
) -> RecordT:
    """Fetch one record by id or raise NotFoundError naming the label."""
    row = require_row(
        store,
        f"SELECT {_columns(columns)} FROM {_table(table)} WHERE id = ?",
        (record_id,),
        f"{label} not found: {record_id}",
    )
    return from_row(record_type, row)


def get_by_code(
    store: Store, record_type: type[RecordT], table: str, columns: str, code: str, label: str
) -> RecordT:
    """Fetch one record by its unique code or raise NotFoundError."""
    row = require_row(
        store,
        f"SELECT {_columns(columns)} FROM {_table(table)} WHERE code = ?",
        (code.strip(),),
        f"{label} not found: {code}",
    )
    return from_row(record_type, row)


def get_optional(
    store: Store,
    record_type: type[RecordT],
    table: str,
    columns: str,
    column: str,
    value: object,
) -> RecordT | None:
    """Fetch one record by a unique column, or None when absent."""
    row = store.query_one(
        f"SELECT {_columns(columns)} FROM {_table(table)} WHERE {_column(column)} = ?", (value,)
    )
    return from_row(record_type, row) if row is not None else None


def list_records(
    store: Store, record_type: type[RecordT], sql: str, params: Sequence[Any] = ()
) -> list[RecordT]:
    """Run a bound SELECT and map every row to the record type."""
    return [from_row(record_type, row) for row in store.query_all(sql, params)]


def list_page(
    store: Store,
    record_type: type[RecordT],
    sql: str,
    params: Sequence[Any] = (),
    *,
    limit: int | None = None,
    offset: int = 0,
    page: tuple[int | None, int] | None = None,
) -> list[RecordT]:
    """list_records with validated LIMIT/OFFSET pagination appended."""
    if page is not None:
        limit, offset = page
    clause, page_params = page_clause(limit, offset)
    return list_records(store, record_type, f"{sql}{clause}", (*params, *page_params))


def list_filtered(
    store: Store,
    record_type: type[RecordT],
    table: str,
    columns: str,
    filters: Sequence[tuple[str, Any]],
    order: str,
    page: tuple[int | None, int] = (None, 0),
) -> list[RecordT]:
    """Paginated table listing with equality filters, skipping None.

    Table, column and order names are internal constants from
    callers; filter values are always bound parameters.
    """
    where, params = where_clause(filters)
    sql = f"SELECT {_columns(columns)} FROM {_table(table)}{where} ORDER BY {_order(order)}"
    return list_page(store, record_type, sql, params, page=page)


def page_sql(
    sql: str,
    params: Sequence[Any],
    *,
    limit: int | None = None,
    offset: int = 0,
    page: tuple[int | None, int] | None = None,
) -> tuple[str, tuple[Any, ...]]:
    """Append validated pagination to a raw SELECT and its parameters."""
    if page is not None:
        limit, offset = page
    clause, page_params = page_clause(limit, offset)
    return f"{sql}{clause}", (*params, *page_params)


def where_clause(filters: Sequence[tuple[str, Any]]) -> tuple[str, tuple[Any, ...]]:
    """Build a WHERE clause from (column, value) pairs, skipping None.

    Column names are internal constants from callers, never user input;
    values are always bound parameters.
    """
    active = [(column, value) for column, value in filters if value is not None]
    if not active:
        return "", ()
    clause = " WHERE " + " AND ".join(f"{_column(column)} = ?" for column, _ in active)
    return clause, tuple(value for _, value in active)


def audit_change(
    store: Store, actor: str, action: str, entity_type: str, entity_id: int, detail: str = ""
) -> None:
    """One-line audit entry for a mutation inside the caller's transaction."""
    store.audit(
        actor=actor, action=action, entity_type=entity_type, entity_id=entity_id, detail=detail
    )


def audit_created(store: Store, *, actor: str, entity_type: str, entity_id: int, code: str) -> None:
    audit_change(store, actor, f"{entity_type}.create", entity_type, entity_id, code)


def ensure_unique_code(store: Store, table: str, code: str, label: str) -> None:
    row = store.query_one(f"SELECT id FROM {_table(table)} WHERE code = ?", (code,))
    if row is not None:
        raise ConflictError(f"{label} code already exists: {code}")


def create_coded(
    store: Store,
    actor: str,
    table: str,
    label: str,
    entity_type: str,
    code: str,
    fields: Mapping[str, object],
    *,
    audit_action: str | None = None,
    audit_entity: tuple[str, int] | None = None,
    audit_detail: str | None = None,
) -> int:
    """Insert a coded entity: uniqueness check, insert, creation audit.

    The three steps every coded creator performs, in the caller's
    transaction, so a duplicate code never leaves a partial row or
    an audit entry for a record that does not exist. Creators whose
    established audit action is not ``<entity>.create`` pass it
    explicitly so history stays comparable across the change; a
    creator audited against a parent entity (an order against its
    standard, a dispatch against its job) passes that entity and
    detail instead of the new row's own identity.
    """
    ensure_unique_code(store, table, code, label)
    entity_id = insert_fields(store, table, {"code": code, **fields})
    if audit_action is None:
        audit_created(store, actor=actor, entity_type=entity_type, entity_id=entity_id, code=code)
    else:
        audit_type, audit_id = audit_entity or (entity_type, entity_id)
        audit_change(store, actor, audit_action, audit_type, audit_id, audit_detail or code)
    return entity_id


def flip_active(
    store: Store,
    *,
    actor: str,
    table: str,
    entity_type: str,
    entity_id: int,
    code: str,
    current: bool,
    active: bool,
    action: str,
    inactive_word: str = "inactive",
    label: str | None = None,
) -> None:
    """Flip an ``active`` flag with its audit entry; caller owns the transaction."""
    if current == active:
        state = "active" if active else inactive_word
        raise ConflictError(f"{label or entity_type} {code} is already {state}")
    store.execute(
        f"UPDATE {_table(table)} SET active = ? WHERE id = ?",
        (1 if active else 0, entity_id),
    )
    store.audit(
        actor=actor, action=action, entity_type=entity_type, entity_id=entity_id, detail=code
    )


def require_status(label: str, code: str, current: str, expected: str) -> None:
    """Refuse a lifecycle transition from the wrong status."""
    if current != expected:
        raise InvalidTransitionError(f"{label} {code} is {current}, not {expected}")


def update_fields(store: Store, table: str, entity_id: int, assignments: dict[str, Any]) -> None:
    """UPDATE named columns of one row; column names are internal constants."""
    columns = ", ".join(f"{_column(column)} = ?" for column in assignments)
    store.execute(
        f"UPDATE {_table(table)} SET {columns} WHERE id = ?",
        (*assignments.values(), entity_id),
    )


def insert_fields(store: Store, table: str, assignments: dict[str, Any]) -> int:
    """INSERT one row from named columns; names are internal constants."""
    columns = ", ".join(_column(column) for column in assignments)
    marks = ", ".join("?" for _ in assignments)
    return store.insert(
        f"INSERT INTO {_table(table)} ({columns}) VALUES ({marks})",
        tuple(assignments.values()),
    )


def validate_status(label: str, status: str | None, allowed: tuple[str, ...]) -> None:
    if status is not None and status not in allowed:
        raise ValidationError(f"unknown {label} status: {status}")


def count_where(store: Store, sql: str, params: Sequence[Any] = ()) -> int:
    row = require_row(store, sql, params, "count query returned no row")
    return int(row[0])


def _convert(annotation: Any, value: Any) -> Any:
    """Convert one SQLite value to the annotated Python type."""
    if value is None:
        return None
    origin = get_origin(annotation)
    if origin is Union or origin is types.UnionType:
        options = [arg for arg in get_args(annotation) if arg is not type(None)]
        if len(options) != 1:
            raise ValidationError(f"unsupported record field type: {annotation}")
        if value == "" and options[0] is not str:
            return None
        return _convert(options[0], value)
    if annotation is bool:
        return bool(value)
    if annotation is int:
        return int(value)
    if annotation is str:
        return str(value)
    if annotation is float:
        return float(value)
    if annotation is date:
        return date.fromisoformat(str(value))
    if annotation is Decimal:
        return Decimal(str(value))
    if isinstance(annotation, type) and issubclass(annotation, Enum):
        return annotation(str(value))
    raise ValidationError(f"unsupported record field type: {annotation}")


@cache
def _hints_for(record_type: type[NamedTuple]) -> dict[str, Any]:
    """Type hints per record class, resolved once (not per row)."""
    return get_type_hints(record_type)


def from_row(record_type: type[RecordT], row: sqlite3.Row) -> RecordT:
    """Build a NamedTuple record from a row, field by field.

    Column names must match field names; fields absent from the row
    fall back to their NamedTuple defaults. This replaces the
    hand-written row mappers that every entity module used to carry,
    with the conversion rules stated once: SQLite integers become
    bool/int, ISO text becomes date, numeric text becomes Decimal,
    and enum fields are constructed from their stored value.
    """
    hints = _hints_for(record_type)
    columns = set(row.keys())
    values = {
        field: _convert(hints[field], row[field])
        for field in record_type._fields
        if field in columns
    }
    return cast(RecordT, record_type(**values))  # type: ignore[call-overload]
