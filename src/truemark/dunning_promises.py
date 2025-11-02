"""Promise-to-pay tracking for dunned invoices.

A promise is the customer's commitment, after a reminder, to pay
a stated amount by a stated date. Only one promise may be
pending per invoice: a renegotiated date cancels the old promise
first, so the trail shows each commitment and how it ended.
While a promise is pending and not yet due, escalation pauses
(see :func:`escalation_paused`); a broken promise resumes it.
"""

from datetime import date
from typing import NamedTuple

from truemark.billing import get_invoice
from truemark.dates import parse_date
from truemark.errors import BlockedError, ConflictError, ValidationError
from truemark.payments import invoice_balance
from truemark.records import audit_change, from_row, insert_fields
from truemark.specs import InvoiceStatus
from truemark.store import Store
from truemark.validation import require_positive_int, require_text

PROMISE_STATUSES = ("pending", "kept", "broken", "cancelled")


class PromiseToPay(NamedTuple):
    id: int
    invoice_id: int
    promised_on: date
    amount_cents: int
    status: str
    recorded_by: str
    recorded_on: date
    resolved_on: date | None
    resolved_by: str
    note: str


def list_promises(store: Store, invoice_id: int) -> list[PromiseToPay]:
    get_invoice(store, invoice_id)
    rows = store.query_all(
        "SELECT id, invoice_id, promised_on, amount_cents, status,"
        " recorded_by, recorded_on, resolved_on, resolved_by, note"
        " FROM invoice_promises WHERE invoice_id = ?"
        " ORDER BY promised_on, id",
        (invoice_id,),
    )
    return [from_row(PromiseToPay, row) for row in rows]


def pending_promise(store: Store, invoice_id: int) -> PromiseToPay | None:
    for promise in list_promises(store, invoice_id):
        if promise.status == "pending":
            return promise
    return None


def record_promise(
    store: Store,
    *,
    actor: str,
    invoice_id: int,
    promised_on: str,
    amount_cents: int,
    recorded_on: str,
    note: str = "",
) -> PromiseToPay:
    promised = parse_date("promised_on", promised_on)
    recorded = parse_date("recorded_on", recorded_on)
    if promised < recorded:
        raise ValidationError("promised_on must not precede recorded_on")
    amount = require_positive_int("amount_cents", amount_cents)
    cleaned_note = require_text("note", note, max_length=500) if note.strip() else ""
    with store.mutation(actor) as actor:
        invoice = get_invoice(store, invoice_id)
        if invoice.status is not InvoiceStatus.ISSUED:
            raise BlockedError(f"invoice {invoice.number} is not open for promises")
        balance = invoice_balance(store, invoice_id).balance_cents
        if amount > balance:
            raise ValidationError(
                f"promise {amount} exceeds invoice {invoice.number} balance {balance}"
            )
        if pending_promise(store, invoice_id) is not None:
            raise ConflictError(f"invoice {invoice.number} already has a pending promise")
        promise_id = insert_fields(
            store,
            "invoice_promises",
            {
                "invoice_id": invoice_id,
                "promised_on": promised.isoformat(),
                "amount_cents": amount,
                "recorded_by": actor,
                "recorded_on": recorded.isoformat(),
                "note": cleaned_note,
            },
        )
        audit_change(
            store,
            actor,
            "invoice.promise",
            "invoice",
            invoice_id,
            f"{invoice.number} promised {amount} by {promised.isoformat()}",
        )
    return PromiseToPay(
        id=promise_id,
        invoice_id=invoice_id,
        promised_on=promised,
        amount_cents=amount,
        status="pending",
        recorded_by=actor,
        recorded_on=recorded,
        resolved_on=None,
        resolved_by="",
        note=cleaned_note,
    )


def escalation_paused(store: Store, invoice_id: int, *, as_of: str) -> bool:
    """True while a pending promise still has time to be kept."""
    pending = pending_promise(store, invoice_id)
    if pending is None:
        return False
    return parse_date("as_of", as_of) <= pending.promised_on
