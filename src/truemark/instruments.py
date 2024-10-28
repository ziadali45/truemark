"""Customer instruments and their calibration due dates.

The next due date is always derived from the last calibration date plus the
instrument's interval in calendar months; it is stored for set-based due
queries but only ever written through that derivation.
"""

import sqlite3
from datetime import date

from truemark.customers import get_customer
from truemark.dates import add_months, optional_date
from truemark.errors import ConflictError, ValidationError
from truemark.records import (
    audit_created,
    require_row,
    row_int,
    row_optional_day,
    row_text,
)
from truemark.specs import Instrument, InstrumentStatus
from truemark.store import Store
from truemark.validation import (
    optional_text,
    page_clause,
    require_actor,
    require_code,
    require_positive_int,
    require_text,
)

_COLUMNS = (
    "id, customer_id, code, instrument_type, description, manufacturer, model, serial, "
    "interval_months, last_calibrated_on, next_due_on, status"
)


def _from_row(row: sqlite3.Row) -> Instrument:
    return Instrument(
        id=row_int(row, "id"),
        customer_id=row_int(row, "customer_id"),
        code=row_text(row, "code"),
        instrument_type=row_text(row, "instrument_type"),
        description=row_text(row, "description"),
        manufacturer=row_text(row, "manufacturer"),
        model=row_text(row, "model"),
        serial=row_text(row, "serial"),
        interval_months=row_int(row, "interval_months"),
        last_calibrated_on=row_optional_day(row, "last_calibrated_on"),
        next_due_on=row_optional_day(row, "next_due_on"),
        status=InstrumentStatus(row_text(row, "status")),
    )


def compute_next_due(last_calibrated_on: date | None, interval_months: int) -> date | None:
    if last_calibrated_on is None:
        return None
    return add_months(last_calibrated_on, interval_months)


def create_instrument(
    store: Store,
    *,
    actor: str,
    customer_id: int,
    code: str,
    description: str,
    serial: str,
    interval_months: int,
    instrument_type: str | None = None,
    manufacturer: str | None = None,
    model: str | None = None,
    last_calibrated_on: str | None = None,
) -> Instrument:
    actor = require_actor(actor)
    code = require_code("code", code)
    description = require_text("description", description)
    serial = require_text("serial", serial)
    interval = require_positive_int("interval_months", interval_months, maximum=120)
    instrument_type = optional_text("instrument_type", instrument_type, max_length=64)
    manufacturer = optional_text("manufacturer", manufacturer, max_length=100)
    model = optional_text("model", model, max_length=100)
    last = optional_date("last_calibrated_on", last_calibrated_on)
    next_due = compute_next_due(last, interval)
    with store.transaction():
        customer = get_customer(store, customer_id)
        if not customer.active:
            raise ConflictError(f"customer {customer.code} is inactive")
        clash = store.query_one(
            "SELECT id FROM instruments WHERE customer_id = ? AND (code = ? OR serial = ?)",
            (customer_id, code, serial),
        )
        if clash is not None:
            raise ConflictError(
                f"instrument code or serial already exists for customer {customer.code}"
            )
        instrument_id = store.insert(
            "INSERT INTO instruments (customer_id, code, instrument_type, description,"
            " manufacturer, model, serial, interval_months, last_calibrated_on, next_due_on)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                customer_id,
                code,
                instrument_type,
                description,
                manufacturer,
                model,
                serial,
                interval,
                last.isoformat() if last else None,
                next_due.isoformat() if next_due else None,
            ),
        )
        audit_created(
            store, actor=actor, entity_type="instrument", entity_id=instrument_id, code=code
        )
    return get_instrument(store, instrument_id)


def get_instrument(store: Store, instrument_id: int) -> Instrument:
    row = require_row(
        store,
        f"SELECT {_COLUMNS} FROM instruments WHERE id = ?",
        (instrument_id,),
        f"instrument not found: {instrument_id}",
    )
    return _from_row(row)


def list_instruments(
    store: Store,
    *,
    customer_id: int | None = None,
    include_retired: bool = False,
    limit: int | None = None,
    offset: int = 0,
) -> list[Instrument]:
    clause, page_params = page_clause(limit, offset)
    rows = store.query_all(
        f"""
        SELECT {_COLUMNS} FROM instruments
        WHERE (? IS NULL OR customer_id = ?)
          AND (? = 1 OR status = 'active')
        ORDER BY customer_id, code{clause}
        """,
        (customer_id, customer_id, 1 if include_retired else 0, *page_params),
    )
    return [_from_row(row) for row in rows]


def record_calibration(
    store: Store, *, actor: str, instrument_id: int, calibrated_on: date
) -> Instrument:
    """Advance last/next-due after a completed calibration; never backwards."""
    actor = require_actor(actor)
    with store.transaction():
        instrument = get_instrument(store, instrument_id)
        if instrument.status is InstrumentStatus.RETIRED:
            raise ConflictError(f"instrument {instrument.code} is retired")
        if instrument.last_calibrated_on and calibrated_on < instrument.last_calibrated_on:
            raise ValidationError(
                f"calibrated_on {calibrated_on} is before previous calibration "
                f"{instrument.last_calibrated_on}"
            )
        next_due = add_months(calibrated_on, instrument.interval_months)
        store.execute(
            "UPDATE instruments SET last_calibrated_on = ?, next_due_on = ? WHERE id = ?",
            (calibrated_on.isoformat(), next_due.isoformat(), instrument_id),
        )
        store.audit(
            actor=actor,
            action="instrument.calibrated",
            entity_type="instrument",
            entity_id=instrument_id,
            detail=f"next due {next_due.isoformat()}",
        )
    return get_instrument(store, instrument_id)


def retire_instrument(store: Store, *, actor: str, instrument_id: int) -> Instrument:
    actor = require_actor(actor)
    with store.transaction():
        instrument = get_instrument(store, instrument_id)
        if instrument.status is InstrumentStatus.RETIRED:
            raise ConflictError(f"instrument {instrument.code} is already retired")
        store.execute("UPDATE instruments SET status = 'retired' WHERE id = ?", (instrument_id,))
        store.audit(
            actor=actor,
            action="instrument.retire",
            entity_type="instrument",
            entity_id=instrument_id,
            detail=instrument.code,
        )
    return get_instrument(store, instrument_id)
