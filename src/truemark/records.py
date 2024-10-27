"""Shared record plumbing for entity modules.

Fetch-or-refuse, unique-code checks and active-flag flips are the same
shape for every entity; they live here once. Table identifiers come from
a closed allowlist (never caller input), values are always bound.
"""

import sqlite3
from collections.abc import Sequence
from datetime import date
from typing import Any

from truemark.errors import ConflictError, NotFoundError, ValidationError
from truemark.store import Store

_TABLES = frozenset(
    {
        "customers",
        "technicians",
        "reference_standards",
        "instruments",
        "calibration_jobs",
        "procedures",
    }
)


def _table(name: str) -> str:
    if name not in _TABLES:
        raise ValidationError(f"unknown table: {name}")
    return name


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


def audit_created(store: Store, *, actor: str, entity_type: str, entity_id: int, code: str) -> None:
    store.audit(
        actor=actor,
        action=f"{entity_type}.create",
        entity_type=entity_type,
        entity_id=entity_id,
        detail=code,
    )


def ensure_unique_code(store: Store, table: str, code: str, label: str) -> None:
    row = store.query_one(f"SELECT id FROM {_table(table)} WHERE code = ?", (code,))
    if row is not None:
        raise ConflictError(f"{label} code already exists: {code}")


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
