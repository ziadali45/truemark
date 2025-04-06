"""Quotations: priced offers that convert to jobs on acceptance.

A quote line names an instrument and optionally a procedure; its
price is snapshotted at quote time (from the procedure list price
unless overridden), so later price changes never rewrite an offer
already made. Acceptance creates one job per line at the quoted
price and applies the procedure template where one was quoted.
Lines live in quotations_lines; lifecycle in quotations_accept.
"""

from datetime import date
from enum import Enum
from typing import NamedTuple

from truemark.customers import get_customer
from truemark.dates import parse_date
from truemark.errors import ConflictError, ValidationError
from truemark.records import (
    audit_created,
    ensure_unique_code,
    from_row,
    insert_fields,
    list_records,
    require_row,
)
from truemark.store import Store
from truemark.validation import optional_text, require_code


class QuotationStatus(str, Enum):
    DRAFT = "draft"
    SENT = "sent"
    ACCEPTED = "accepted"
    DECLINED = "declined"
    EXPIRED = "expired"


class QuoteLine(NamedTuple):
    id: int
    quotation_id: int
    instrument_id: int
    procedure_id: int | None
    description: str
    unit_price_cents: int
    job_id: int | None


class Quotation(NamedTuple):
    id: int
    code: str
    customer_id: int
    status: QuotationStatus
    issued_on: date
    valid_until: date
    notes: str
    total_cents: int = 0
    lines: tuple[QuoteLine, ...] = ()


_COLUMNS = "id, code, customer_id, status, issued_on, valid_until, notes"
LINE_COLUMNS = (
    "id, quotation_id, instrument_id, procedure_id, description, unit_price_cents, job_id"
)


def _lines_for(store: Store, quotation_id: int) -> tuple[QuoteLine, ...]:
    return tuple(
        list_records(
            store,
            QuoteLine,
            f"SELECT {LINE_COLUMNS} FROM quote_lines WHERE quotation_id = ? ORDER BY id",
            (quotation_id,),
        )
    )


def get_quotation(store: Store, quotation_id: int) -> Quotation:
    row = require_row(
        store,
        f"SELECT {_COLUMNS} FROM quotations WHERE id = ?",
        (quotation_id,),
        f"quotation not found: {quotation_id}",
    )
    base = from_row(Quotation, row)
    lines = _lines_for(store, quotation_id)
    return base._replace(total_cents=sum(line.unit_price_cents for line in lines), lines=lines)


def create_quotation(
    store: Store,
    *,
    actor: str,
    code: str,
    customer_id: int,
    issued_on: str,
    valid_until: str,
    notes: str | None = None,
) -> Quotation:
    code = require_code("code", code)
    issued = parse_date("issued_on", issued_on)
    valid = parse_date("valid_until", valid_until)
    if valid < issued:
        raise ValidationError("valid_until is before issued_on")
    notes_text = optional_text("notes", notes)
    with store.mutation(actor) as actor:
        customer = get_customer(store, customer_id)
        if not customer.active:
            raise ConflictError(f"customer {customer.code} is inactive")
        ensure_unique_code(store, "quotations", code, "quotation")
        quotation_id = insert_fields(
            store,
            "quotations",
            {
                "code": code,
                "customer_id": customer_id,
                "issued_on": issued.isoformat(),
                "valid_until": valid.isoformat(),
                "notes": notes_text,
            },
        )
        audit_created(
            store, actor=actor, entity_type="quotation", entity_id=quotation_id, code=code
        )
    return get_quotation(store, quotation_id)
