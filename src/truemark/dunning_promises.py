"""Promise-to-pay tracking for dunned invoices.

A promise is the customer's commitment, after a reminder, to pay
a stated amount by a stated date. Only one promise may be
pending per invoice. A pending promise may be renegotiated a
limited number of times and only so far past its original date;
every superseded date and amount stays in the renegotiation
history. While a promise is pending and not yet due, escalation
pauses (see :func:`escalation_paused`); a broken promise resumes it.
"""

from datetime import date
from typing import NamedTuple

from truemark.billing import get_invoice
from truemark.dates import parse_date
from truemark.errors import BlockedError, ConflictError, NotFoundError, ValidationError
from truemark.payments import invoice_balance
from truemark.records import audit_change, from_row, insert_fields, update_fields
from truemark.specs import InvoiceStatus
from truemark.store import Store
from truemark.validation import require_choice, require_positive_int, require_text

PROMISE_STATUSES = ("pending", "kept", "broken", "cancelled")
MAX_RENEGOTIATIONS = 3
MAX_EXTENSION_DAYS = 60
_COLUMNS = (
    "id, invoice_id, promised_on, amount_cents, status,"
    " recorded_by, recorded_on, resolved_on, resolved_by, note"
)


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
        "SELECT " + _COLUMNS + " FROM invoice_promises WHERE invoice_id = ?"
        " ORDER BY promised_on, id",
        (invoice_id,),
    )
    return [from_row(PromiseToPay, row) for row in rows]


def get_promise(store: Store, promise_id: int) -> PromiseToPay:
    row = store.query_one(
        "SELECT " + _COLUMNS + " FROM invoice_promises WHERE id = ?", (promise_id,)
    )
    if row is None:
        raise NotFoundError(f"promise {promise_id} does not exist")
    return from_row(PromiseToPay, row)


def pending_promise(store: Store, invoice_id: int) -> PromiseToPay | None:
    get_invoice(store, invoice_id)
    row = store.query_one(
        "SELECT " + _COLUMNS + " FROM invoice_promises"
        " WHERE invoice_id = ? AND status = 'pending' ORDER BY promised_on, id LIMIT 1",
        (invoice_id,),
    )
    return from_row(PromiseToPay, row) if row is not None else None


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


def _paid_between(store: Store, promise: PromiseToPay, until: date) -> int:
    row = store.query_one(
        "SELECT COALESCE(SUM(amount_cents), 0) AS total FROM payments"
        " WHERE invoice_id = ? AND received_on >= ? AND received_on <= ?",
        (promise.invoice_id, promise.recorded_on.isoformat(), until.isoformat()),
    )
    return int(row["total"]) if row is not None else 0


def resolve_promise(
    store: Store,
    *,
    actor: str,
    promise_id: int,
    outcome: str,
    resolved_on: str,
) -> PromiseToPay:
    """Close a pending promise as kept, broken or cancelled.

    Kept is verified against payments actually received since the
    promise was recorded; broken cannot be declared before the
    promised date has passed.
    """
    require_choice("outcome", outcome, ("kept", "broken", "cancelled"))
    resolved = parse_date("resolved_on", resolved_on)
    with store.mutation(actor) as actor:
        promise = get_promise(store, promise_id)
        if promise.status != "pending":
            raise ConflictError(f"promise {promise_id} is already {promise.status}")
        if resolved < promise.recorded_on:
            raise ValidationError("resolved_on must not precede recorded_on")
        if outcome == "kept" and _paid_between(store, promise, resolved) < promise.amount_cents:
            raise BlockedError("payments received do not cover the promised amount")
        if outcome == "broken" and resolved <= promise.promised_on:
            raise BlockedError("promise is not broken until its date has passed")
        update_fields(
            store,
            "invoice_promises",
            promise_id,
            {"status": outcome, "resolved_on": resolved.isoformat(), "resolved_by": actor},
        )
        audit_change(
            store,
            actor,
            "invoice.promise_resolved",
            "invoice",
            promise.invoice_id,
            f"promise {promise_id} {outcome}",
        )
    return promise._replace(status=outcome, resolved_on=resolved, resolved_by=actor)


class OverduePromise(NamedTuple):
    promise_id: int
    invoice_id: int
    number: str
    customer_code: str
    promised_on: date
    amount_cents: int
    days_late: int


def overdue_promises(store: Store, *, as_of: str) -> list[OverduePromise]:
    """Pending promises whose date passed, latest breach first."""
    when = parse_date("as_of", as_of)
    rows = store.query_all(
        "SELECT p.id AS promise_id, p.invoice_id, i.number,"
        " c.code AS customer_code, p.promised_on, p.amount_cents"
        " FROM invoice_promises p"
        " JOIN invoices i ON i.id = p.invoice_id"
        " JOIN customers c ON c.id = i.customer_id"
        " WHERE p.status = 'pending' AND p.promised_on < ?"
        " ORDER BY p.promised_on, i.number",
        (when.isoformat(),),
    )
    result: list[OverduePromise] = []
    for row in rows:
        promised = date.fromisoformat(str(row["promised_on"]))
        result.append(
            OverduePromise(
                promise_id=int(row["promise_id"]),
                invoice_id=int(row["invoice_id"]),
                number=str(row["number"]),
                customer_code=str(row["customer_code"]),
                promised_on=promised,
                amount_cents=int(row["amount_cents"]),
                days_late=(when - promised).days,
            )
        )
    return sorted(result, key=lambda entry: (-entry.days_late, entry.number))


def promise_summary(store: Store) -> dict[str, object]:
    """Outcome counts and kept rate across every promise made."""
    rows = store.query_all(
        "SELECT status, COUNT(*) AS total, SUM(amount_cents) AS amount"
        " FROM invoice_promises GROUP BY status"
    )
    counts = {status: 0 for status in PROMISE_STATUSES}
    amounts = {status: 0 for status in PROMISE_STATUSES}
    for row in rows:
        counts[str(row["status"])] = int(row["total"])
        amounts[str(row["status"])] = int(row["amount"] or 0)
    decided = counts["kept"] + counts["broken"]
    kept_rate = round(100.0 * counts["kept"] / decided, 1) if decided else 0.0
    return {"counts": counts, "amounts_cents": amounts, "kept_rate_percent": kept_rate}


class Renegotiation(NamedTuple):
    id: int
    promise_id: int
    old_promised_on: date
    new_promised_on: date
    old_amount_cents: int
    new_amount_cents: int
    reason: str
    renegotiated_by: str
    renegotiated_on: date


def renegotiation_history(store: Store, invoice_id: int) -> list[Renegotiation]:
    """Every renegotiation across the invoice's promises, in order."""
    get_invoice(store, invoice_id)
    rows = store.query_all(
        "SELECT r.id, r.promise_id, r.old_promised_on, r.new_promised_on,"
        " r.old_amount_cents, r.new_amount_cents, r.reason,"
        " r.renegotiated_by, r.renegotiated_on"
        " FROM promise_renegotiations r"
        " JOIN invoice_promises p ON p.id = r.promise_id"
        " WHERE p.invoice_id = ? ORDER BY r.renegotiated_on, r.id",
        (invoice_id,),
    )
    return [from_row(Renegotiation, row) for row in rows]


def renegotiate_promise(
    store: Store,
    *,
    actor: str,
    promise_id: int,
    new_promised_on: str,
    renegotiated_on: str,
    reason: str,
    amount_cents: int | None = None,
) -> PromiseToPay:
    """Move a pending promise, within count and extension limits.

    At most ``MAX_RENEGOTIATIONS`` moves, and the new date may not
    sit more than ``MAX_EXTENSION_DAYS`` past the date originally
    promised, so renegotiation cannot defer collection forever.
    Bringing the date forward is always allowed. The amount may
    change but never above the invoice balance still outstanding.
    """
    new_date = parse_date("new_promised_on", new_promised_on)
    moved_on = parse_date("renegotiated_on", renegotiated_on)
    cleaned_reason = require_text("reason", reason, max_length=500)
    if new_date < moved_on:
        raise ValidationError("new_promised_on must not precede renegotiated_on")
    if amount_cents is not None:
        amount_cents = require_positive_int("amount_cents", amount_cents)
    with store.mutation(actor) as actor:
        promise = get_promise(store, promise_id)
        if promise.status != "pending":
            raise ConflictError(f"promise {promise_id} is already {promise.status}")
        if moved_on < promise.recorded_on:
            raise ValidationError("renegotiated_on must not precede recorded_on")
        history = [
            entry
            for entry in renegotiation_history(store, promise.invoice_id)
            if entry.promise_id == promise_id
        ]
        if len(history) >= MAX_RENEGOTIATIONS:
            raise BlockedError(
                f"promise {promise_id} already renegotiated {MAX_RENEGOTIATIONS} times"
            )
        original = history[0].old_promised_on if history else promise.promised_on
        if (new_date - original).days > MAX_EXTENSION_DAYS:
            raise BlockedError(
                f"new date is more than {MAX_EXTENSION_DAYS} days past"
                f" the original promise {original.isoformat()}"
            )
        new_amount = promise.amount_cents if amount_cents is None else amount_cents
        if new_date == promise.promised_on and new_amount == promise.amount_cents:
            raise ValidationError("renegotiation changes neither date nor amount")
        balance = invoice_balance(store, promise.invoice_id).balance_cents
        if new_amount > balance:
            raise ValidationError(f"promise {new_amount} exceeds invoice balance {balance}")
        insert_fields(
            store,
            "promise_renegotiations",
            {
                "promise_id": promise_id,
                "old_promised_on": promise.promised_on.isoformat(),
                "new_promised_on": new_date.isoformat(),
                "old_amount_cents": promise.amount_cents,
                "new_amount_cents": new_amount,
                "reason": cleaned_reason,
                "renegotiated_by": actor,
                "renegotiated_on": moved_on.isoformat(),
            },
        )
        update_fields(
            store,
            "invoice_promises",
            promise_id,
            {"promised_on": new_date.isoformat(), "amount_cents": new_amount},
        )
        audit_change(
            store,
            actor,
            "invoice.promise_renegotiated",
            "invoice",
            promise.invoice_id,
            f"promise {promise_id} moved to {new_date.isoformat()}: {cleaned_reason}",
        )
    return promise._replace(promised_on=new_date, amount_cents=new_amount)
