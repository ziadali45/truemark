"""Credit notes against invoice balances."""

from truemark.billing import get_invoice, transition_invoice
from truemark.dates import parse_date
from truemark.errors import ConflictError, ValidationError
from truemark.money import require_cents
from truemark.payments import CreditNote, require_open_balance
from truemark.records import audit_change, from_row, insert_fields, list_records, require_row
from truemark.specs import InvoiceStatus
from truemark.store import Store
from truemark.validation import require_code, require_text

_COLUMNS = "id, code, invoice_id, amount_cents, reason, issued_on, issued_by"


def issue_credit_note(
    store: Store,
    *,
    actor: str,
    invoice_id: int,
    code: str,
    amount_cents: int,
    reason: str,
    issued_on: str,
) -> CreditNote:
    """Credit part or all of an invoice balance, with a recorded reason."""
    code = require_code("code", code)
    amount_cents = require_cents("amount", amount_cents)
    if amount_cents == 0:
        raise ValidationError("credit amount must be positive")
    reason = require_text("reason", reason, max_length=1000)
    issued = parse_date("issued_on", issued_on)
    with store.mutation(actor) as actor:
        balance = require_open_balance(store, invoice_id, amount_cents)
        if store.query_one("SELECT id FROM credit_notes WHERE code = ?", (code,)):
            raise ConflictError(f"credit note code already exists: {code}")
        credit_id = insert_fields(
            store,
            "credit_notes",
            {
                "code": code,
                "invoice_id": invoice_id,
                "amount_cents": amount_cents,
                "reason": reason,
                "issued_on": issued.isoformat(),
                "issued_by": actor,
            },
        )
        audit_change(
            store,
            actor,
            "invoice.credit_note",
            "invoice",
            invoice_id,
            f"{balance.number}:{code}:{amount_cents}",
        )
        if balance.balance_cents == amount_cents and balance.status == "issued":
            transition_invoice(store, actor=actor, invoice_id=invoice_id, target=InvoiceStatus.PAID)
    row = require_row(
        store,
        f"SELECT {_COLUMNS} FROM credit_notes WHERE id = ?",
        (credit_id,),
        f"credit note not found: {credit_id}",
    )
    return from_row(CreditNote, row)


def list_credit_notes(store: Store, invoice_id: int) -> list[CreditNote]:
    get_invoice(store, invoice_id)
    return list_records(
        store,
        CreditNote,
        f"SELECT {_COLUMNS} FROM credit_notes WHERE invoice_id = ? ORDER BY issued_on, id",
        (invoice_id,),
    )
