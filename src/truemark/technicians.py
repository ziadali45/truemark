"""Laboratory technicians and their competency levels (1 junior - 5 lead)."""

import sqlite3

from truemark.records import (
    audit_created,
    ensure_unique_code,
    flip_active,
    require_row,
    row_int,
    row_text,
)
from truemark.specs import Technician
from truemark.store import Store
from truemark.validation import (
    optional_email,
    page_clause,
    require_actor,
    require_code,
    require_positive_int,
    require_text,
)

_COLUMNS = "id, code, name, email, competency_level, active"


def _from_row(row: sqlite3.Row) -> Technician:
    return Technician(
        id=row_int(row, "id"),
        code=row_text(row, "code"),
        name=row_text(row, "name"),
        email=row_text(row, "email"),
        competency_level=row_int(row, "competency_level"),
        active=bool(row["active"]),
    )


def create_technician(
    store: Store,
    *,
    actor: str,
    code: str,
    name: str,
    competency_level: int,
    email: str | None = None,
) -> Technician:
    actor = require_actor(actor)
    code = require_code("code", code)
    name = require_text("name", name)
    level = require_positive_int("competency_level", competency_level, maximum=5)
    email = optional_email(email)
    with store.transaction():
        ensure_unique_code(store, "technicians", code, "technician")
        technician_id = store.insert(
            "INSERT INTO technicians (code, name, email, competency_level) VALUES (?, ?, ?, ?)",
            (code, name, email, level),
        )
        audit_created(
            store, actor=actor, entity_type="technician", entity_id=technician_id, code=code
        )
    return get_technician(store, technician_id)


def get_technician(store: Store, technician_id: int) -> Technician:
    row = require_row(
        store,
        f"SELECT {_COLUMNS} FROM technicians WHERE id = ?",
        (technician_id,),
        f"technician not found: {technician_id}",
    )
    return _from_row(row)


def get_technician_by_code(store: Store, code: str) -> Technician:
    row = require_row(
        store,
        f"SELECT {_COLUMNS} FROM technicians WHERE code = ?",
        (code.strip(),),
        f"technician not found: {code}",
    )
    return _from_row(row)


def list_technicians(
    store: Store, *, active_only: bool = False, limit: int | None = None, offset: int = 0
) -> list[Technician]:
    clause, page_params = page_clause(limit, offset)
    rows = store.query_all(
        f"SELECT {_COLUMNS} FROM technicians WHERE (? = 0 OR active = 1) ORDER BY code{clause}",
        (1 if active_only else 0, *page_params),
    )
    return [_from_row(row) for row in rows]


def set_technician_active(
    store: Store, *, actor: str, technician_id: int, active: bool
) -> Technician:
    actor = require_actor(actor)
    with store.transaction():
        technician = get_technician(store, technician_id)
        flip_active(
            store,
            actor=actor,
            table="technicians",
            entity_type="technician",
            entity_id=technician_id,
            code=technician.code,
            current=technician.active,
            active=active,
            action="technician.activate" if active else "technician.deactivate",
        )
    return get_technician(store, technician_id)
