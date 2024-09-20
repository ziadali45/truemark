"""Laboratory technicians and their competency levels (1 junior - 5 lead)."""

import sqlite3

from truemark.errors import ConflictError, NotFoundError
from truemark.specs import Technician
from truemark.store import Store
from truemark.validation import (
    optional_email,
    require_actor,
    require_code,
    require_positive_int,
    require_text,
)

_COLUMNS = "id, code, name, email, competency_level, active"


def _from_row(row: sqlite3.Row) -> Technician:
    return Technician(
        id=int(row["id"]),
        code=str(row["code"]),
        name=str(row["name"]),
        email=str(row["email"]),
        competency_level=int(row["competency_level"]),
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
        if store.query_one("SELECT id FROM technicians WHERE code = ?", (code,)) is not None:
            raise ConflictError(f"technician code already exists: {code}")
        technician_id = store.insert(
            "INSERT INTO technicians (code, name, email, competency_level) VALUES (?, ?, ?, ?)",
            (code, name, email, level),
        )
        store.audit(
            actor=actor,
            action="technician.create",
            entity_type="technician",
            entity_id=technician_id,
            detail=code,
        )
    return get_technician(store, technician_id)


def get_technician(store: Store, technician_id: int) -> Technician:
    row = store.query_one(f"SELECT {_COLUMNS} FROM technicians WHERE id = ?", (technician_id,))
    if row is None:
        raise NotFoundError(f"technician not found: {technician_id}")
    return _from_row(row)


def get_technician_by_code(store: Store, code: str) -> Technician:
    row = store.query_one(f"SELECT {_COLUMNS} FROM technicians WHERE code = ?", (code.strip(),))
    if row is None:
        raise NotFoundError(f"technician not found: {code}")
    return _from_row(row)


def list_technicians(store: Store, *, active_only: bool = False) -> list[Technician]:
    rows = store.query_all(
        f"""
        SELECT {_COLUMNS} FROM technicians
        WHERE (? = 0 OR active = 1)
        ORDER BY code
        """,
        (1 if active_only else 0,),
    )
    return [_from_row(row) for row in rows]


def set_technician_active(
    store: Store, *, actor: str, technician_id: int, active: bool
) -> Technician:
    actor = require_actor(actor)
    with store.transaction():
        technician = get_technician(store, technician_id)
        if technician.active == active:
            raise ConflictError(
                f"technician {technician.code} is already {'active' if active else 'inactive'}"
            )
        store.execute(
            "UPDATE technicians SET active = ? WHERE id = ?",
            (1 if active else 0, technician_id),
        )
        store.audit(
            actor=actor,
            action="technician.activate" if active else "technician.deactivate",
            entity_type="technician",
            entity_id=technician_id,
            detail=technician.code,
        )
    return get_technician(store, technician_id)
