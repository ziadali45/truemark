"""Versioned JSON bundle (v2) of master data, for moving between labs.

A bundle carries customers, technicians, reference standards, procedures
(with their points) and instruments, referenced by code throughout so it
stays meaningful against a different database. The checksum covers the
canonical ``{format, version, entities}`` payload — not ``exported_at``,
so re-exporting unchanged data reproduces the same checksum and the
round-trip comparison is exact. Import goes through the same domain
creators as the CLI; a record that already exists identically is
skipped, one that exists differently is a conflict (never silently
overwritten), and the rest still land.
"""

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import NamedTuple

from truemark.audit_export import canonical
from truemark.customers import create_customer, get_customer_by_code, set_customer_active
from truemark.errors import ConflictError, TruemarkError, ValidationError
from truemark.exporting import write_text_atomic
from truemark.importing import check_fields, int_field, text_field
from truemark.instruments import create_instrument, retire_instrument
from truemark.procedures import add_procedure_point, create_procedure, set_procedure_active
from truemark.standards import create_standard, retire_standard
from truemark.store import Store
from truemark.technicians import create_technician, set_technician_active
from truemark.validation import require_actor

FORMAT = "truemark.bundle"
VERSION = 2

# Entity -> export query. The query's select list is the field list (see
# _fields), so export and import validation can never drift apart.
# Queries order by code so two exports of the same data agree exactly.
_EXPORTS: dict[str, str] = {
    "customers": "SELECT code, name, email, address, active FROM customers ORDER BY code",
    "technicians": (
        "SELECT code, name, email, competency_level, active FROM technicians ORDER BY code"
    ),
    "standards": (
        "SELECT code, name, serial, traceability_ref, calibrated_on, expires_on,"
        " uncertainty, unit, active FROM reference_standards ORDER BY code"
    ),
    "procedures": (
        "SELECT id, code, name, instrument_type, required_competency, price_cents, active"
        " FROM procedures ORDER BY code"
    ),
    "instruments": (
        "SELECT c.code AS customer_code, i.code, i.instrument_type, i.description,"
        " i.manufacturer, i.model, i.serial, i.interval_months, i.last_calibrated_on, i.status"
        " FROM instruments i JOIN customers c ON c.id = i.customer_id"
        " ORDER BY c.code, i.code"
    ),
}
_POINTS_SQL = (
    "SELECT label, nominal, unit, tolerance_plus, tolerance_minus, uncertainty, sort_order"
    " FROM procedure_points WHERE procedure_id = ? ORDER BY sort_order, label"
)


def _fields(sql: str) -> tuple[str, ...]:
    """Exported field names from a query's select list (aliases win)."""
    select = sql.removeprefix("SELECT ").split(" FROM ")[0]
    names = []
    for part in select.split(", "):
        names.append(part.rsplit(" AS ", 1)[-1].rsplit(".", 1)[-1].strip())
    return tuple(name for name in names if name != "id")


class BundleExportResult(NamedTuple):
    path: str
    checksum: str
    exported_at: str
    counts: dict[str, int]


def bundle_entities(store: Store) -> dict[str, list[dict[str, object]]]:
    """The entity payload of a bundle, exactly as it would be written."""
    entities: dict[str, list[dict[str, object]]] = {}
    for name, sql in _EXPORTS.items():
        records: list[dict[str, object]] = []
        for row in store.query_all(sql):
            record: dict[str, object] = {}
            for field in _fields(sql):
                value = row[field]
                record[field] = bool(value) if field == "active" else value
            if name == "procedures":
                record["points"] = _procedure_points(store, int(row["id"]))
            records.append(record)
        entities[name] = records
    return entities


def _procedure_points(store: Store, procedure_id: int) -> list[dict[str, object]]:
    rows = store.query_all(_POINTS_SQL, (procedure_id,))
    return [{field: row[field] for field in _fields(_POINTS_SQL)} for row in rows]


def bundle_checksum(entities: dict[str, list[dict[str, object]]]) -> str:
    payload = {"format": FORMAT, "version": VERSION, "entities": entities}
    return hashlib.sha256(canonical(payload).encode()).hexdigest()


def export_bundle(store: Store, *, output: Path, force: bool = False) -> BundleExportResult:
    if output.exists() and not force:
        raise ConflictError(f"export file already exists: {output} (pass --force)")
    entities = bundle_entities(store)
    exported_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    payload = {
        "format": FORMAT,
        "version": VERSION,
        "exported_at": exported_at,
        "entities": entities,
        "checksum": bundle_checksum(entities),
    }
    write_text_atomic(output, json.dumps(payload, indent=2, ensure_ascii=False) + "\n", force=force)
    counts = {name: len(records) for name, records in entities.items()}
    return BundleExportResult(str(output), payload["checksum"], exported_at, counts)


class BundleItem(NamedTuple):
    entity: str
    code: str
    outcome: str  # created | skipped | conflict
    message: str = ""


class BundleImportReport(NamedTuple):
    created: int
    skipped: int
    conflicts: int
    items: tuple[BundleItem, ...]


def _read_bundle(path: Path) -> dict[str, list[dict[str, object]]]:
    """Parse and structurally validate a bundle; refuse it whole if bad.

    Wrong format/version, unknown top-level or entity keys, a checksum
    mismatch or non-list entities raise ``ValidationError`` before
    anything is imported. Per-record problems are conflicts instead, so
    one bad record never blocks its neighbours.
    """
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ValidationError(f"cannot read bundle {path}: {exc.strerror or exc}") from exc
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValidationError(f"bundle {path} is not valid JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise ValidationError("bundle must be a JSON object")
    if set(data) != {"format", "version", "exported_at", "entities", "checksum"}:
        raise ValidationError(f"bundle fields {sorted(data)} do not match the v2 shape")
    if data["format"] != FORMAT:
        raise ValidationError(f"not a truemark bundle: format {data['format']!r}")
    if data["version"] != VERSION:
        raise ValidationError(f"unsupported bundle version {data['version']!r}")
    entities = data["entities"]
    if not isinstance(entities, dict) or set(entities) != set(_EXPORTS):
        raise ValidationError(f"bundle entities must be exactly {sorted(_EXPORTS)}")
    for name, records in entities.items():
        if not isinstance(records, list) or not all(isinstance(r, dict) for r in records):
            raise ValidationError(f"bundle entity {name} must be a list of objects")
    if data["checksum"] != bundle_checksum(entities):
        raise ValidationError("bundle checksum mismatch: file was altered after export")
    return entities


def _record_key(entity: str, record: dict[str, object]) -> str:
    code = record.get("code")
    if entity == "instruments":
        return f"{record.get('customer_code')}/{code}"
    return str(code)


def _existing_index(store: Store) -> dict[tuple[str, str], dict[str, object]]:
    """Current records by (entity, code), in bundle payload shape."""
    index: dict[tuple[str, str], dict[str, object]] = {}
    for entity, records in bundle_entities(store).items():
        for record in records:
            index[(entity, _record_key(entity, record))] = record
    return index


def _bool_field(record: dict[str, object], name: str) -> bool:
    value = record.get(name)
    if not isinstance(value, bool):
        raise ValidationError(f"{name} must be true or false, got {value!r}")
    return value


Record = dict[str, object]


def _create_customer(store: Store, actor: str, record: Record, defer: list[int]) -> None:
    check_fields(record, required=_fields(_EXPORTS["customers"]))
    customer = create_customer(
        store,
        actor=actor,
        code=text_field(record, "code"),
        name=text_field(record, "name"),
        email=text_field(record, "email") or None,
        address=text_field(record, "address"),
    )
    if not _bool_field(record, "active"):
        defer.append(customer.id)  # instruments may still need an active customer


def _create_technician(store: Store, actor: str, record: Record, defer: list[int]) -> None:
    check_fields(record, required=_fields(_EXPORTS["technicians"]))
    technician = create_technician(
        store,
        actor=actor,
        code=text_field(record, "code"),
        name=text_field(record, "name"),
        competency_level=int_field(record, "competency_level"),
        email=text_field(record, "email") or None,
    )
    if not _bool_field(record, "active"):
        set_technician_active(store, actor=actor, technician_id=technician.id, active=False)


def _create_standard(store: Store, actor: str, record: Record, defer: list[int]) -> None:
    fields = _fields(_EXPORTS["standards"])
    check_fields(record, required=fields)
    values = {name: text_field(record, name) for name in fields if name != "active"}
    standard = create_standard(store, actor=actor, **values)
    if not _bool_field(record, "active"):
        retire_standard(store, actor=actor, standard_id=standard.id)


def _create_procedure(store: Store, actor: str, record: Record, defer: list[int]) -> None:
    check_fields(record, required=(*_fields(_EXPORTS["procedures"]), "points"))
    procedure = create_procedure(
        store,
        actor=actor,
        code=text_field(record, "code"),
        name=text_field(record, "name"),
        instrument_type=text_field(record, "instrument_type"),
        required_competency=int_field(record, "required_competency"),
        price_cents=int_field(record, "price_cents"),
    )
    points = record["points"]
    if not isinstance(points, list):
        raise ValidationError("points must be a list")
    for point in points:
        if not isinstance(point, dict):
            raise ValidationError("each procedure point must be an object")
        check_fields(point, required=_fields(_POINTS_SQL))
        add_procedure_point(
            store,
            actor=actor,
            procedure_id=procedure.id,
            label=text_field(point, "label"),
            nominal=text_field(point, "nominal"),
            unit=text_field(point, "unit"),
            tolerance_plus=text_field(point, "tolerance_plus"),
            tolerance_minus=text_field(point, "tolerance_minus"),
            uncertainty=text_field(point, "uncertainty"),
            sort_order=int_field(point, "sort_order"),
        )
    if not _bool_field(record, "active"):
        set_procedure_active(store, actor=actor, procedure_id=procedure.id, active=False)


def _create_instrument(store: Store, actor: str, record: Record, defer: list[int]) -> None:
    check_fields(record, required=_fields(_EXPORTS["instruments"]))
    if record["status"] not in ("active", "retired"):
        raise ValidationError(f"status must be active or retired, got {record['status']!r}")
    customer = get_customer_by_code(store, text_field(record, "customer_code"))
    instrument = create_instrument(
        store,
        actor=actor,
        customer_id=customer.id,
        code=text_field(record, "code"),
        description=text_field(record, "description"),
        serial=text_field(record, "serial"),
        interval_months=int_field(record, "interval_months"),
        instrument_type=text_field(record, "instrument_type") or None,
        manufacturer=text_field(record, "manufacturer") or None,
        model=text_field(record, "model") or None,
        last_calibrated_on=text_field(record, "last_calibrated_on") or None,
    )
    if record["status"] == "retired":
        retire_instrument(store, actor=actor, instrument_id=instrument.id)


_CREATORS = {
    "customers": _create_customer,
    "technicians": _create_technician,
    "standards": _create_standard,
    "procedures": _create_procedure,
    "instruments": _create_instrument,
}


def import_bundle(store: Store, *, actor: str, path: Path) -> BundleImportReport:
    """Import a bundle; identical records skip, differing ones conflict."""
    actor = require_actor(actor)
    entities = _read_bundle(path)
    existing = _existing_index(store)
    items: list[BundleItem] = []
    defer: list[int] = []
    with store.transaction():
        for entity in _EXPORTS:  # dependency order, whatever the file's key order
            for record in entities[entity]:
                key = _record_key(entity, record)
                prior = existing.get((entity, key))
                if prior is not None:
                    outcome = "skipped" if prior == record else "conflict"
                    message = "" if outcome == "skipped" else "already exists with different data"
                    items.append(BundleItem(entity, key, outcome, message))
                    continue
                try:
                    with store.savepoint():
                        _CREATORS[entity](store, actor, record, defer)
                except TruemarkError as error:
                    items.append(BundleItem(entity, key, "conflict", error.message))
                else:
                    existing[(entity, key)] = record
                    items.append(BundleItem(entity, key, "created"))
        for customer_id in defer:
            set_customer_active(store, actor=actor, customer_id=customer_id, active=False)
        created = sum(1 for item in items if item.outcome == "created")
        skipped = sum(1 for item in items if item.outcome == "skipped")
        conflicts = sum(1 for item in items if item.outcome == "conflict")
        store.audit(
            actor=actor,
            action="bundle.import",
            entity_type="bundle",
            entity_id=0,
            detail=f"{path.name}: {created} created, {skipped} skipped, {conflicts} conflicts",
        )
    return BundleImportReport(created, skipped, conflicts, tuple(items))
