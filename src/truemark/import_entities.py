"""Per-entity import definitions: field sets and row-to-creator mapping.

Rows reference related records by code, not internal id, so an import file
stays meaningful against a different database. Every row goes through the
same domain creator as the CLI, so import can never bypass a rule.
"""

from pathlib import Path

from truemark.customers import create_customer, get_customer_by_code
from truemark.importing import (
    ImportReport,
    Row,
    check_fields,
    int_field,
    read_rows,
    run_import,
    text_field,
)
from truemark.instruments import create_instrument
from truemark.standards import create_standard
from truemark.store import Store


def import_customers(
    store: Store, *, actor: str, path: Path, file_format: str | None = None
) -> ImportReport:
    rows = read_rows(path, file_format)

    def create_one(row: Row) -> str:
        check_fields(row, required=("code", "name"), optional=("email",))
        customer = create_customer(
            store,
            actor=actor,
            code=text_field(row, "code"),
            name=text_field(row, "name"),
            email=text_field(row, "email") or None,
        )
        return customer.code

    return run_import(store, actor=actor, entity="customers", rows=rows, create_one=create_one)


def import_instruments(
    store: Store, *, actor: str, path: Path, file_format: str | None = None
) -> ImportReport:
    rows = read_rows(path, file_format)

    def create_one(row: Row) -> str:
        check_fields(
            row,
            required=("customer_code", "code", "description", "serial", "interval_months"),
            optional=("manufacturer", "model", "last_calibrated_on", "instrument_type"),
        )
        customer = get_customer_by_code(store, text_field(row, "customer_code"))
        instrument = create_instrument(
            store,
            actor=actor,
            customer_id=customer.id,
            code=text_field(row, "code"),
            description=text_field(row, "description"),
            serial=text_field(row, "serial"),
            interval_months=int_field(row, "interval_months"),
            instrument_type=text_field(row, "instrument_type") or None,
            manufacturer=text_field(row, "manufacturer") or None,
            model=text_field(row, "model") or None,
            last_calibrated_on=text_field(row, "last_calibrated_on") or None,
        )
        return f"{customer.code}/{instrument.code}"

    return run_import(store, actor=actor, entity="instruments", rows=rows, create_one=create_one)


def import_standards(
    store: Store, *, actor: str, path: Path, file_format: str | None = None
) -> ImportReport:
    rows = read_rows(path, file_format)

    def create_one(row: Row) -> str:
        fields = (
            "code",
            "name",
            "serial",
            "traceability_ref",
            "calibrated_on",
            "expires_on",
            "uncertainty",
            "unit",
        )
        check_fields(row, required=fields)
        values = {name: text_field(row, name) for name in fields}
        standard = create_standard(store, actor=actor, **values)
        return standard.code

    return run_import(store, actor=actor, entity="standards", rows=rows, create_one=create_one)
