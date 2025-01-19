"""Imports for actors and environmental readings.

Same rules as the master-data imports: rows go through the domain
creators, unknown fields are refused per row, and a refused row does
not block its neighbours.
"""

from collections.abc import Callable
from pathlib import Path
from typing import Any

from truemark.actors import register_actor
from truemark.environment import record_reading
from truemark.importing import ImportReport, Row, check_fields, read_rows, run_import, text_field
from truemark.instruments import get_instrument_by_code
from truemark.jobs import apply_procedure, create_job
from truemark.money import parse_cents
from truemark.procedures import get_procedure_by_code
from truemark.standards import get_standard_by_code
from truemark.store import Store
from truemark.technicians import get_technician_by_code


def import_actors(
    store: Store, *, actor: str, path: Path, file_format: str | None = None
) -> ImportReport:
    """Register actors from a file; the importing actor must be admin
    once the registry is active, exactly as with the CLI."""
    rows = read_rows(path, file_format)

    def create_one(row: Row) -> str:
        check_fields(row, required=("code", "name", "role"))
        registered = register_actor(
            store,
            actor=actor,
            code=text_field(row, "code"),
            name=text_field(row, "name"),
            role=text_field(row, "role"),
        )
        return registered.code

    return run_import(store, actor=actor, entity="actors", rows=rows, create_one=create_one)


def import_environment(
    store: Store, *, actor: str, path: Path, file_format: str | None = None
) -> ImportReport:
    """Record condition readings from a logger export file."""
    rows = read_rows(path, file_format)

    def create_one(row: Row) -> str:
        check_fields(
            row,
            required=("location", "temperature_c", "humidity_pct", "recorded_on"),
            optional=("notes",),
        )
        reading = record_reading(
            store,
            actor=actor,
            location=text_field(row, "location"),
            temperature_c=text_field(row, "temperature_c"),
            humidity_pct=text_field(row, "humidity_pct"),
            recorded_on=text_field(row, "recorded_on"),
            notes=text_field(row, "notes") or None,
        )
        return f"{reading.location}@{reading.recorded_on.isoformat()}"

    return run_import(store, actor=actor, entity="environment", rows=rows, create_one=create_one)


def import_jobs(
    store: Store, *, actor: str, path: Path, file_format: str | None = None
) -> ImportReport:
    """Create jobs from a file, resolving related records by code.

    Required: code, instrument_code, received_on. Optional:
    technician_code, standard_code, procedure_code (template points
    are applied), promised_on, price (USD amount), notes.
    """
    rows = read_rows(path, file_format)

    def optional_id(row: Row, field: str, lookup: Callable[[Store, str], Any]) -> int | None:
        code = text_field(row, field)
        if not code:
            return None
        return int(lookup(store, code).id)

    def create_one(row: Row) -> str:
        check_fields(
            row,
            required=("code", "instrument_code", "received_on"),
            optional=(
                "technician_code",
                "standard_code",
                "procedure_code",
                "promised_on",
                "price",
                "notes",
            ),
        )
        instrument = get_instrument_by_code(store, text_field(row, "instrument_code"))
        price = text_field(row, "price")
        job = create_job(
            store,
            actor=actor,
            code=text_field(row, "code"),
            instrument_id=instrument.id,
            received_on=text_field(row, "received_on"),
            technician_id=optional_id(row, "technician_code", get_technician_by_code),
            standard_id=optional_id(row, "standard_code", get_standard_by_code),
            promised_on=text_field(row, "promised_on") or None,
            price_cents=parse_cents("price", price) if price else 0,
            notes=text_field(row, "notes") or None,
        )
        procedure_code = text_field(row, "procedure_code")
        if procedure_code:
            procedure = get_procedure_by_code(store, procedure_code)
            apply_procedure(store, actor=actor, job_id=job.id, procedure_id=procedure.id)
        return job.code

    return run_import(store, actor=actor, entity="jobs", rows=rows, create_one=create_one)
