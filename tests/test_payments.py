"""Payments, credit notes, and invoice balances."""

from datetime import date

import pytest

from helpers import ACTOR, make_completed_job
from truemark import payments, payments_credit, reports
from truemark.billing import create_invoice, get_invoice, transition_invoice
from truemark.errors import ConflictError, ValidationError
from truemark.instruments import get_instrument
from truemark.jobs import get_job
from truemark.specs import InvoiceStatus
from truemark.store import Store


def issued_invoice(store: Store) -> int:
    job = make_completed_job(store)
    customer_id = get_instrument(store, get_job(store, job.id).instrument_id).customer_id
    invoice = create_invoice(
        store, actor=ACTOR, customer_id=customer_id, number="INV-1", job_ids=[job.id]
    )
    transition_invoice(
        store, actor=ACTOR, invoice_id=invoice.id, target=InvoiceStatus.ISSUED, on="2026-12-12"
    )
    return invoice.id


def pay_partly_and_credit(store: Store, invoice_id: int) -> None:
    """Pay 5000 and credit 2000 against a 15000 invoice, leaving 8000."""
    payments.record_payment(
        store,
        actor=ACTOR,
        invoice_id=invoice_id,
        amount_cents=5000,
        method="cash",
        received_on="2026-12-15",
    )
    payments_credit.issue_credit_note(
        store,
        actor=ACTOR,
        invoice_id=invoice_id,
        code="CN-1",
        amount_cents=2000,
        reason="goodwill",
        issued_on="2026-12-16",
    )


def test_partial_then_full_payment_marks_paid(store: Store) -> None:
    invoice_id = issued_invoice(store)
    payments.record_payment(
        store,
        actor=ACTOR,
        invoice_id=invoice_id,
        amount_cents=5000,
        method="bank_transfer",
        received_on="2026-12-15",
        reference="TXN-1",
    )
    balance = payments.invoice_balance(store, invoice_id)
    assert (balance.paid_cents, balance.balance_cents, balance.status) == (5000, 10000, "issued")
    payments.record_payment(
        store,
        actor=ACTOR,
        invoice_id=invoice_id,
        amount_cents=10000,
        method="card",
        received_on="2026-12-20",
    )
    balance = payments.invoice_balance(store, invoice_id)
    assert balance.balance_cents == 0
    assert get_invoice(store, invoice_id).status is InvoiceStatus.PAID
    assert [item.method for item in payments.list_payments(store, invoice_id)] == [
        "bank_transfer",
        "card",
    ]


def test_overpayment_and_bad_method_refused(store: Store) -> None:
    invoice_id = issued_invoice(store)
    with pytest.raises(ValidationError, match="exceeds"):
        payments.record_payment(
            store,
            actor=ACTOR,
            invoice_id=invoice_id,
            amount_cents=15001,
            method="cash",
            received_on="2026-12-15",
        )
    with pytest.raises(ValidationError, match="method must be one of"):
        payments.record_payment(
            store,
            actor=ACTOR,
            invoice_id=invoice_id,
            amount_cents=100,
            method="barter",
            received_on="2026-12-15",
        )


def test_credit_note_reduces_balance(store: Store) -> None:
    invoice_id = issued_invoice(store)
    note = payments_credit.issue_credit_note(
        store,
        actor=ACTOR,
        invoice_id=invoice_id,
        code="CN-1",
        amount_cents=3000,
        reason="Goodwill discount agreed after late delivery",
        issued_on="2026-12-16",
    )
    assert note.code == "CN-1"
    balance = payments.invoice_balance(store, invoice_id)
    assert (balance.credited_cents, balance.balance_cents) == (3000, 12000)
    with pytest.raises(ConflictError, match="already exists"):
        payments_credit.issue_credit_note(
            store,
            actor=ACTOR,
            invoice_id=invoice_id,
            code="CN-1",
            amount_cents=100,
            reason="duplicate",
            issued_on="2026-12-17",
        )
    payments.record_payment(
        store,
        actor=ACTOR,
        invoice_id=invoice_id,
        amount_cents=12000,
        method="bank_transfer",
        received_on="2026-12-20",
    )
    assert get_invoice(store, invoice_id).status is InvoiceStatus.PAID


def test_aging_outstanding_is_net_of_payments(store: Store) -> None:
    invoice_id = issued_invoice(store)
    payments.record_payment(
        store,
        actor=ACTOR,
        invoice_id=invoice_id,
        amount_cents=5000,
        method="cash",
        received_on="2026-12-15",
    )
    aging = reports.invoice_aging(store, as_of=date(2026, 12, 20))
    current = aging[0]
    assert current.bucket == "current"
    assert current.invoices == 1
    assert current.outstanding_cents == 10000


def test_customer_statement_and_overdue(store: Store) -> None:
    invoice_id = issued_invoice(store)
    pay_partly_and_credit(store, invoice_id)
    customer_id = get_instrument(store, get_job(store, 1).instrument_id).customer_id
    statement = reports.customer_statement(
        store, customer_id=customer_id, start=date(2026, 12, 1), end=date(2026, 12, 31)
    )
    assert [(entry.kind, entry.balance_cents) for entry in statement] == [
        ("invoice", 15000),
        ("payment", 10000),
        ("credit_note", 8000),
    ]
    overdue = reports.overdue_invoices(store, as_of=date(2027, 2, 1))
    assert len(overdue) == 1
    assert overdue[0].balance_cents == 8000
    assert overdue[0].level == "reminder"
    assert reports.overdue_invoices(store, as_of=date(2026, 12, 20)) == []
