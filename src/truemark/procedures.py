"""Calibration procedure templates per instrument type.

A procedure names the measurement points a calibration of that instrument
type must cover and the minimum technician competency it requires.
Applying a procedure to a job copies its points onto the job (the job's
points are then frozen history, unaffected by later template edits) and
links the job to the procedure so competency can be gated.
"""

from truemark import records
from truemark.errors import BlockedError, ConflictError, ValidationError
from truemark.money import require_cents
from truemark.records import (
    audit_change,
    audit_created,
    ensure_unique_code,
    flip_active,
    get_record,
    insert_fields,
    list_filtered,
    list_records,
)
from truemark.specs import Procedure, ProcedurePoint
from truemark.store import Store
from truemark.validation import (
    parse_point_spec,
    require_code,
    require_positive_int,
    require_text,
)

_COLUMNS = (
    "id, code, name, instrument_type, required_competency, active, price_cents, "
    "temp_min_c, temp_max_c, humidity_min_pct, humidity_max_pct, env_policy, estimated_minutes"
)
_POINT_COLUMNS = (
    "id, procedure_id, label, nominal, unit, tolerance_plus, tolerance_minus, "
    "uncertainty, sort_order"
)


def create_procedure(
    store: Store,
    *,
    actor: str,
    code: str,
    name: str,
    instrument_type: str,
    required_competency: int,
    price_cents: int = 0,
) -> Procedure:
    code = require_code("code", code)
    name = require_text("name", name)
    instrument_type = require_text("instrument_type", instrument_type, max_length=64)
    level = require_positive_int("required_competency", required_competency, maximum=5)
    price_cents = require_cents("price", price_cents)
    with store.mutation(actor) as actor:
        ensure_unique_code(store, "procedures", code, "procedure")
        procedure_id = insert_fields(
            store,
            "procedures",
            {
                "code": code,
                "name": name,
                "instrument_type": instrument_type,
                "required_competency": level,
                "price_cents": price_cents,
            },
        )
        audit_created(
            store, actor=actor, entity_type="procedure", entity_id=procedure_id, code=code
        )
    return get_procedure(store, procedure_id)


def get_procedure(store: Store, procedure_id: int) -> Procedure:
    return get_record(store, Procedure, "procedures", _COLUMNS, procedure_id, "procedure")


def get_procedure_by_code(store: Store, code: str) -> Procedure:
    return records.get_by_code(store, Procedure, "procedures", _COLUMNS, code, "procedure")


def list_procedures(
    store: Store,
    *,
    instrument_type: str | None = None,
    active_only: bool = False,
    limit: int | None = None,
    offset: int = 0,
) -> list[Procedure]:
    return list_filtered(
        store,
        Procedure,
        "procedures",
        _COLUMNS,
        [("instrument_type", instrument_type), ("active", 1 if active_only else None)],
        "instrument_type, code",
        (limit, offset),
    )


def set_procedure_active(store: Store, *, actor: str, procedure_id: int, active: bool) -> Procedure:
    with store.mutation(actor) as actor:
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
    with store.mutation(actor) as actor:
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
        label, nominal, unit, tol_plus, tol_minus, uncertainty = spec.storage_values()
        point_id = insert_fields(
            store,
            "procedure_points",
            {
                "procedure_id": procedure_id,
                "label": label,
                "nominal": nominal,
                "unit": unit,
                "tolerance_plus": tol_plus,
                "tolerance_minus": tol_minus,
                "uncertainty": uncertainty,
                "sort_order": sort_order,
            },
        )
        audit_change(
            store,
            actor,
            "procedure.point_add",
            "procedure",
            procedure_id,
            f"{procedure.code}:{spec.label}",
        )
    return get_procedure_point(store, point_id)


def get_procedure_point(store: Store, point_id: int) -> ProcedurePoint:
    return get_record(
        store, ProcedurePoint, "procedure_points", _POINT_COLUMNS, point_id, "procedure point"
    )


def list_procedure_points(store: Store, procedure_id: int) -> list[ProcedurePoint]:
    get_procedure(store, procedure_id)
    return list_records(
        store,
        ProcedurePoint,
        f"SELECT {_POINT_COLUMNS} FROM procedure_points"
        " WHERE procedure_id = ? ORDER BY sort_order, label",
        (procedure_id,),
    )


def set_procedure_price(
    store: Store, *, actor: str, procedure_id: int, price_cents: int
) -> Procedure:
    """Set the list price quoted for work under this procedure.

    Existing quotations keep their snapshotted line prices; only new
    quote lines see the new list price.
    """
    price_cents = require_cents("price", price_cents)
    with store.mutation(actor) as actor:
        procedure = get_procedure(store, procedure_id)
        if procedure.price_cents == price_cents:
            raise ConflictError(f"procedure {procedure.code} already priced at {price_cents}")
        store.execute(
            "UPDATE procedures SET price_cents = ? WHERE id = ?", (price_cents, procedure_id)
        )
        audit_change(
            store,
            actor,
            "procedure.price",
            "procedure",
            procedure_id,
            f"{procedure.code}:{procedure.price_cents}->{price_cents}",
        )
    return get_procedure(store, procedure_id)
