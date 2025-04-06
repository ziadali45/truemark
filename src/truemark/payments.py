"""Payments against invoices and the resulting balance.

An invoice balance is its total minus payments minus credit notes
(see payments_credit). Recording a payment that brings an issued
invoice to zero moves it to paid automatically; partial payments
leave it issued with the remaining balance explicit. Overpayment is
refused — money received beyond the balance belongs on a credit
note or a refund workflow, not silently absorbed. The manual paid
transition remains available for legacy invoices settled outside
the system.
"""

from datetime import date
from typing import NamedTuple

from truemark.billing import get_invoice, transition_invoice
from truemark.dates import parse_date
from truemark.errors import ConflictError, ValidationError
from truemark.money import require_cents
from truemark.records import audit_change, from_row, insert_fields, list_records, require_row
from truemark.specs import InvoiceStatus
from truemark.store import Store
from truemark.validation import optional_text

METHODS = ("bank_transfer", "card", "cash", "cheque", "other")
_COLUMNS = "id, invoice_id, amount_cents, method, reference, received_on, recorded_by"


class Payment(NamedTuple):
    id: int
    invoice_id: int
    amount_cents: int
    method: str
    reference: str
    received_on: date
    recorded_by: str


class CreditNote(NamedTuple):
    id: int
    code: str
    invoice_id: int
    amount_cents: int
    reason: str
    issued_on: date
    issued_by: str


class InvoiceBalance(NamedTuple):
    invoice_id: int
    number: str
    status: str
    total_cents: int
    paid_cents: int
    credited_cents: int
    balance_cents: int


def parse_method(value: str) -> str:
    cleaned = value.strip().lower()
    if cleaned not in METHODS:
        raise ValidationError(f"method must be one of: {', '.join(METHODS)}; got {value!r}")
    return cleaned


def invoice_balance(store: Store, invoice_id: int) -> InvoiceBalance:
    invoice = get_invoice(store, invoice_id)
    paid = store.query_one(
        "SELECT COALESCE(SUM(amount_cents), 0) AS total FROM payments WHERE invoice_id = ?",
        (invoice_id,),
    )
    credited = store.query_one(
        "SELECT COALESCE(SUM(amount_cents), 0) AS total FROM credit_notes WHERE invoice_id = ?",
        (invoice_id,),
    )
    paid_cents = int(paid["total"]) if paid else 0
    credited_cents = int(credited["total"]) if credited else 0
    return InvoiceBalance(
        invoice_id=invoice.id,
        number=invoice.number,
        status=invoice.status.value,
        total_cents=invoice.total_cents,
        paid_cents=paid_cents,
        credited_cents=credited_cents,
        balance_cents=invoice.total_cents - paid_cents - credited_cents,
    )


def require_open_balance(store: Store, invoice_id: int, amount_cents: int) -> InvoiceBalance:
    balance = invoice_balance(store, invoice_id)
    if balance.status in ("draft", "void"):
        raise ConflictError(f"invoice {balance.number} is {balance.status}; no payments apply")
    if amount_cents > balance.balance_cents:
        raise ValidationError(
            f"amount {amount_cents} exceeds invoice {balance.number} "
            f"balance {balance.balance_cents}"
        )
    return balance


def record_payment(
    store: Store,
    *,
    actor: str,
    invoice_id: int,
    amount_cents: int,
    method: str,
    received_on: str,
    reference: str | None = None,
) -> Payment:
    amount_cents = require_cents("amount", amount_cents)
    if amount_cents == 0:
        raise ValidationError("payment amount must be positive")
    method = parse_method(method)
    received = parse_date("received_on", received_on)
    reference_text = optional_text("reference", reference, max_length=200)
    with store.mutation(actor) as actor:
        balance = require_open_balance(store, invoice_id, amount_cents)
        payment_id = insert_fields(
            store,
            "payments",
            {
                "invoice_id": invoice_id,
                "amount_cents": amount_cents,
                "method": method,
                "reference": reference_text,
                "received_on": received.isoformat(),
                "recorded_by": actor,
            },
        )
        audit_change(
            store,
            actor,
            "invoice.payment",
            "invoice",
            invoice_id,
            f"{balance.number}:{amount_cents}:{method}",
        )
        if balance.balance_cents == amount_cents and balance.status == "issued":
            transition_invoice(store, actor=actor, invoice_id=invoice_id, target=InvoiceStatus.PAID)
    row = require_row(
        store,
        f"SELECT {_COLUMNS} FROM payments WHERE id = ?",
        (payment_id,),
        f"payment not found: {payment_id}",
    )
    return from_row(Payment, row)


def list_payments(store: Store, invoice_id: int) -> list[Payment]:
    get_invoice(store, invoice_id)
    return list_records(
        store,
        Payment,
        f"SELECT {_COLUMNS} FROM payments WHERE invoice_id = ? ORDER BY received_on, id",
        (invoice_id,),
    )
