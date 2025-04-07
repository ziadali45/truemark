"""Quotation lines: priced instrument/procedure pairs on an offer."""

from truemark.errors import ConflictError, ValidationError
from truemark.instruments import get_instrument
from truemark.money import require_cents
from truemark.procedures import get_procedure
from truemark.quotations import LINE_COLUMNS, QuotationStatus, QuoteLine, get_quotation
from truemark.records import audit_change, from_row, insert_fields, require_row
from truemark.store import Store
from truemark.validation import optional_text


def add_quote_line(
    store: Store,
    *,
    actor: str,
    quotation_id: int,
    instrument_id: int,
    procedure_id: int | None = None,
    description: str | None = None,
    unit_price_cents: int | None = None,
) -> QuoteLine:
    """Add a priced line; price defaults to the procedure list price."""
    if unit_price_cents is not None:
        unit_price_cents = require_cents("unit_price", unit_price_cents)
    description_text = optional_text("description", description, max_length=500)
    with store.mutation(actor) as actor:
        quote = get_quotation(store, quotation_id)
        if quote.status not in (QuotationStatus.DRAFT, QuotationStatus.SENT):
            raise ConflictError(f"quotation {quote.code} is {quote.status.value}; lines frozen")
        instrument = get_instrument(store, instrument_id)
        if instrument.customer_id != quote.customer_id:
            raise ValidationError(
                f"instrument {instrument.code} does not belong to the quoted customer"
            )
        price = unit_price_cents
        if procedure_id is not None:
            procedure = get_procedure(store, procedure_id)
            if not procedure.active:
                raise ConflictError(f"procedure {procedure.code} is inactive")
            if instrument.instrument_type != procedure.instrument_type:
                raise ValidationError(
                    f"procedure {procedure.code} is for {procedure.instrument_type!r},"
                    f" instrument {instrument.code} is {instrument.instrument_type!r}"
                )
            if price is None:
                price = procedure.price_cents
            if not description_text:
                description_text = f"{procedure.name} for {instrument.code}"
        if price is None:
            raise ValidationError("unit_price_cents is required without a procedure")
        if not description_text:
            description_text = f"Calibration of {instrument.code}"
        line_id = insert_fields(
            store,
            "quote_lines",
            {
                "quotation_id": quotation_id,
                "instrument_id": instrument_id,
                "procedure_id": procedure_id,
                "description": description_text,
                "unit_price_cents": price,
            },
        )
        audit_change(
            store,
            actor,
            "quotation.line_add",
            "quotation",
            quotation_id,
            f"{quote.code}:{instrument.code}:{price}",
        )
    row = require_row(
        store,
        f"SELECT {LINE_COLUMNS} FROM quote_lines WHERE id = ?",
        (line_id,),
        f"quote line not found: {line_id}",
    )
    return from_row(QuoteLine, row)
