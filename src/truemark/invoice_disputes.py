"""Invoice disputes: open, respond, resolve, with credit linkage.

A dispute freezes part of an issued invoice's balance while the
customer's objection is examined. The disputed total across open
disputes can never exceed the balance still owing, so the same
money is not argued over twice. Resolution is explicit: a credit
note linked to the dispute, a rebill, or no action with the
response on record. Rejection and withdrawal are separate endings,
so reporting can tell a refused claim from a dropped one.
"""

from datetime import date
from typing import NamedTuple

from truemark import records
from truemark.dates import parse_date
from truemark.errors import BlockedError, ValidationError
from truemark.money import require_cents
from truemark.payments import invoice_balance
from truemark.store import Store
from truemark.validation import require_choice, require_code, require_text

CATEGORIES = ("price", "quality", "quantity", "tax", "other")
STATUSES = ("open", "responded", "resolved", "rejected", "withdrawn")
RESOLUTIONS = ("credit", "rebill", "no_action")


class InvoiceDispute(NamedTuple):
    id: int
    code: str
    invoice_id: int
    category: str
    disputed_cents: int
    status: str
    reason: str
    opened_by: str
    opened_on: date
    response: str
    responded_by: str
    responded_on: date | None
    resolution: str
    resolved_by: str
    resolved_on: date | None
    credit_note_id: int | None


_COLUMNS = (
    "id, code, invoice_id, category, disputed_cents, status, reason,"
    " opened_by, opened_on, response, responded_by, responded_on,"
    " resolution, resolved_by, resolved_on, credit_note_id"
)


def open_dispute(
    store: Store,
    *,
    actor: str,
    code: str,
    invoice_id: int,
    category: str,
    disputed_cents: int,
    reason: str,
    opened_on: str,
) -> InvoiceDispute:
    cleaned = require_code("code", code)
    require_choice("category", category, CATEGORIES)
    amount = require_cents("disputed", disputed_cents)
    if amount == 0:
        raise ValidationError("disputed amount must be positive")
    day = parse_date("opened_on", opened_on)
    with store.mutation(actor) as actor:
        balance = invoice_balance(store, invoice_id)
        if balance.status != "issued":
            raise BlockedError(
                f"invoice {balance.number} is {balance.status}; only issued invoices dispute"
            )
        already = records.count_where(
            store,
            "SELECT COALESCE(SUM(disputed_cents), 0) FROM invoice_disputes"
            " WHERE invoice_id = ? AND status IN ('open', 'responded')",
            (invoice_id,),
        )
        if already + amount > balance.balance_cents:
            raise BlockedError(
                f"disputed {already + amount} exceeds invoice {balance.number}"
                f" balance {balance.balance_cents}"
            )
        dispute_id = records.create_coded(
            store,
            actor,
            "invoice_disputes",
            "invoice dispute",
            "invoice_dispute",
            cleaned,
            {
                "invoice_id": invoice_id,
                "category": category,
                "disputed_cents": amount,
                "reason": require_text("reason", reason, max_length=1000),
                "opened_by": actor,
                "opened_on": day.isoformat(),
            },
            audit_action="invoice.dispute_open",
            audit_entity=("invoice", invoice_id),
            audit_detail=f"{balance.number}:{cleaned}:{amount}",
        )
    return get_dispute(store, dispute_id)


def get_dispute(store: Store, dispute_id: int) -> InvoiceDispute:
    args = (store, InvoiceDispute, "invoice_disputes", _COLUMNS)
    return records.get_record(*args, dispute_id, "invoice dispute")


def list_disputes(
    store: Store,
    *,
    invoice_id: int | None = None,
    status: str | None = None,
    limit: int | None = None,
    offset: int = 0,
) -> list[InvoiceDispute]:
    records.validate_status("invoice dispute", status, STATUSES)
    args = (store, InvoiceDispute, "invoice_disputes", _COLUMNS)
    filters = [("invoice_id", invoice_id), ("status", status)]
    return records.list_filtered(*args, filters, "opened_on, code", (limit, offset))
