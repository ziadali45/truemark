"""Imports for actors and environmental readings.

Same rules as the master-data imports: rows go through the domain
creators, unknown fields are refused per row, and a refused row does
not block its neighbours.
"""

from pathlib import Path

from truemark.actors import register_actor
from truemark.environment import record_reading
from truemark.importing import ImportReport, Row, check_fields, read_rows, run_import, text_field
from truemark.store import Store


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
