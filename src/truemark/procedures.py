"""Calibration procedure templates per instrument type.

A procedure names the measurement points a calibration of that instrument
type must cover and the minimum technician competency it requires.
Applying a procedure to a job copies its points onto the job (the job's
points are then frozen history, unaffected by later template edits) and
links the job to the procedure so competency can be gated.
"""

import sqlite3
from decimal import Decimal

from truemark.errors import BlockedError, ConflictError, ValidationError
from truemark.records import (
    audit_created,
    ensure_unique_code,
    flip_active,
    page_clause,
    require_row,
)
from truemark.specs import Procedure, ProcedurePoint
from truemark.store import Store
from truemark.validation import (
    parse_point_spec,
    require_actor,
    require_code,
    require_positive_int,
    require_text,
)

_COLUMNS = "id, code, name, instrument_type, required_competency, active"
_POINT_COLUMNS = (
    "id, procedure_id, label, nominal, unit, tolerance_plus, tolerance_minus, "
    "uncertainty, sort_order"
)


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
        audit_created(
            store, actor=actor, entity_type="procedure", entity_id=procedure_id, code=code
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
    store: Store,
    *,
    instrument_type: str | None = None,
    active_only: bool = False,
    limit: int | None = None,
    offset: int = 0,
) -> list[Procedure]:
    clause, page_params = page_clause(limit, offset)
    rows = store.query_all(
        f"""
        SELECT {_COLUMNS} FROM procedures
        WHERE (? IS NULL OR instrument_type = ?)
          AND (? = 0 OR active = 1)
        ORDER BY instrument_type, code{clause}
        """,
        (instrument_type, instrument_type, 1 if active_only else 0, *page_params),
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


def _point_from_row(row: sqlite3.Row) -> ProcedurePoint:
    return ProcedurePoint(
        id=int(row["id"]),
        procedure_id=int(row["procedure_id"]),
        label=str(row["label"]),
        nominal=Decimal(str(row["nominal"])),
        unit=str(row["unit"]),
        tolerance_plus=Decimal(str(row["tolerance_plus"])),
        tolerance_minus=Decimal(str(row["tolerance_minus"])),
        uncertainty=Decimal(str(row["uncertainty"])),
        sort_order=int(row["sort_order"]),
    )


def add_procedure_point(
    store: Store,
    *,
    actor: str,
    procedure_id: int,
    label: str,
    nominal: str,
    unit: str,
    tolerance_plus: str,
    tolerance_minus: str,
    uncertainty: str,
    sort_order: int = 0,
) -> ProcedurePoint:
    actor = require_actor(actor)
    spec = parse_point_spec(
        label=label,
        nominal=nominal,
        unit=unit,
        tolerance_plus=tolerance_plus,
        tolerance_minus=tolerance_minus,
        uncertainty=uncertainty,
    )
    if isinstance(sort_order, bool) or not isinstance(sort_order, int) or sort_order < 0:
        raise ValidationError(f"sort_order must be a non-negative integer, got {sort_order!r}")
    with store.transaction():
        procedure = get_procedure(store, procedure_id)
        if not procedure.active:
            raise BlockedError(f"procedure {procedure.code} is inactive")
        clash = store.query_one(
            "SELECT id FROM procedure_points WHERE procedure_id = ? AND label = ?",
            (procedure_id, spec.label),
        )
        if clash is not None:
            raise ConflictError(
                f"point label already exists on procedure {procedure.code}: {spec.label}"
            )
        point_id = store.insert(
            "INSERT INTO procedure_points (procedure_id, label, nominal, unit,"
            " tolerance_plus, tolerance_minus, uncertainty, sort_order)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (procedure_id, *spec.storage_values(), sort_order),
        )
        store.audit(
            actor=actor,
            action="procedure.point_add",
            entity_type="procedure",
            entity_id=procedure_id,
            detail=f"{procedure.code}:{spec.label}",
        )
    return get_procedure_point(store, point_id)


def get_procedure_point(store: Store, point_id: int) -> ProcedurePoint:
    row = require_row(
        store,
        f"SELECT {_POINT_COLUMNS} FROM procedure_points WHERE id = ?",
        (point_id,),
        f"procedure point not found: {point_id}",
    )
    return _point_from_row(row)


def list_procedure_points(store: Store, procedure_id: int) -> list[ProcedurePoint]:
    get_procedure(store, procedure_id)
    rows = store.query_all(
        f"SELECT {_POINT_COLUMNS} FROM procedure_points"
        " WHERE procedure_id = ? ORDER BY sort_order, label",
        (procedure_id,),
    )
    return [_point_from_row(row) for row in rows]
