"""Calibration procedure templates per instrument type.

A procedure names the measurement points a calibration of that instrument
type must cover and the minimum technician competency it requires.
Applying a procedure to a job copies its points onto the job (the job's
points are then frozen history, unaffected by later template edits) and
links the job to the procedure so competency can be gated.
"""

import sqlite3

from truemark.records import ensure_unique_code, flip_active, require_row
from truemark.specs import Procedure
from truemark.store import Store
from truemark.validation import (
    require_actor,
    require_code,
    require_positive_int,
    require_text,
)

_COLUMNS = "id, code, name, instrument_type, required_competency, active"


def _from_row(row: sqlite3.Row) -> Procedure:
    return Procedure(
        id=int(row["id"]),
        code=str(row["code"]),
        name=str(row["name"]),
        instrument_type=str(row["instrument_type"]),
        required_competency=int(row["required_competency"]),
        active=bool(row["active"]),
    )


def create_procedure(
    store: Store,
    *,
    actor: str,
    code: str,
    name: str,
    instrument_type: str,
    required_competency: int,
) -> Procedure:
    actor = require_actor(actor)
    code = require_code("code", code)
    name = require_text("name", name)
    instrument_type = require_text("instrument_type", instrument_type, max_length=64)
    level = require_positive_int("required_competency", required_competency, maximum=5)
    with store.transaction():
        ensure_unique_code(store, "procedures", code, "procedure")
        procedure_id = store.insert(
            "INSERT INTO procedures (code, name, instrument_type, required_competency)"
            " VALUES (?, ?, ?, ?)",
            (code, name, instrument_type, level),
        )
        store.audit(
            actor=actor,
            action="procedure.create",
            entity_type="procedure",
            entity_id=procedure_id,
            detail=code,
        )
    return get_procedure(store, procedure_id)


def get_procedure(store: Store, procedure_id: int) -> Procedure:
    row = require_row(
        store,
        f"SELECT {_COLUMNS} FROM procedures WHERE id = ?",
        (procedure_id,),
        f"procedure not found: {procedure_id}",
    )
    return _from_row(row)


def list_procedures(
    store: Store, *, instrument_type: str | None = None, active_only: bool = False
) -> list[Procedure]:
    rows = store.query_all(
        f"""
        SELECT {_COLUMNS} FROM procedures
        WHERE (? IS NULL OR instrument_type = ?)
          AND (? = 0 OR active = 1)
        ORDER BY instrument_type, code
        """,
        (instrument_type, instrument_type, 1 if active_only else 0),
    )
    return [_from_row(row) for row in rows]


def set_procedure_active(store: Store, *, actor: str, procedure_id: int, active: bool) -> Procedure:
    actor = require_actor(actor)
    with store.transaction():
        procedure = get_procedure(store, procedure_id)
        flip_active(
            store,
            actor=actor,
            table="procedures",
            entity_type="procedure",
            entity_id=procedure_id,
            code=procedure.code,
            current=procedure.active,
            active=active,
            action="procedure.activate" if active else "procedure.deactivate",
        )
    return get_procedure(store, procedure_id)
