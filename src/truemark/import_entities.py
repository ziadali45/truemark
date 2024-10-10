"""Per-entity import definitions: field sets and row-to-creator mapping.

Rows reference related records by code, not internal id, so an import file
stays meaningful against a different database. Every row goes through the
same domain creator as the CLI, so import can never bypass a rule.
"""

from pathlib import Path

from truemark.customers import create_customer
from truemark.importing import ImportReport, Row, check_fields, read_rows, run_import, text_field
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
