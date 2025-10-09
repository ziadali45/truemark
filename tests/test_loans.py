"""Instrument loans: lifecycle, charges, invoicing, reports."""

import pytest

from helpers import ACTOR, make_customer, make_instrument
from truemark.branches import create_branch
from truemark.errors import BlockedError, ConflictError, InvalidTransitionError, ValidationError
from truemark.loans import (
    cancel_loan,
    checkout_loan,
    create_loan,
    get_loan,
    list_loans,
    loan_charges,
    return_loan,
)
from truemark.loans_billing import invoice_loan, loan_summary, overdue_loans
from truemark.store import Store


def _loan(store: Store, code: str = "LOAN-1", rate_kind: str = "daily") -> int:
    customer = make_customer(store, code=f"CUST-{code}")
    instrument = make_instrument(store, customer.id, code=f"INST-{code}")
    loan = create_loan(
        store,
        actor=ACTOR,
        code=code,
        instrument_id=instrument.id,
        customer_id=customer.id,
        rate_kind=rate_kind,
        rate_cents=1000,
        overdue_rate_cents=250,
        deposit_cents=5000,
        starts_on="2026-12-01",
        due_on="2026-12-08",
    )
    return loan.id


def test_daily_loan_overdue_damage_and_invoice(store: Store) -> None:
    loan_id = _loan(store)
    checkout_loan(store, actor=ACTOR, loan_id=loan_id, checked_out_on="2026-12-01")
    overdue = overdue_loans(store, as_of="2026-12-10")
    assert len(overdue) == 1
    assert overdue[0].days_overdue == 2
    assert overdue[0].overdue_cents == 500
    returned = return_loan(
        store,
        actor=ACTOR,
        loan_id=loan_id,
        returned_on="2026-12-10",
        condition="damaged",
        damage_cents=3000,
    )
    assert returned.deposit_status == "applied"
    charges = loan_charges(returned)
    assert charges.billable_days == 9
    assert charges.rental_cents == 9000
    assert charges.overdue_cents == 500
    assert charges.total_cents == 12500
    assert charges.deposit_applied_cents == 5000
    assert charges.amount_due_cents == 7500
    invoice = invoice_loan(store, actor=ACTOR, loan_id=loan_id, number="INV-LOAN-1")
    assert invoice.total_cents == 7500
    assert invoice.lines[0].loan_id == loan_id
    assert invoice.lines[0].job_id is None
    assert get_loan(store, loan_id).status == "invoiced"
    with pytest.raises(InvalidTransitionError):
        invoice_loan(store, actor=ACTOR, loan_id=loan_id, number="INV-LOAN-2")


def test_weekly_rate_rounds_up_and_deposit_refunded(store: Store) -> None:
    loan_id = _loan(store, code="LOAN-W", rate_kind="weekly")
    checkout_loan(store, actor=ACTOR, loan_id=loan_id, checked_out_on="2026-12-01")
    returned = return_loan(
        store, actor=ACTOR, loan_id=loan_id, returned_on="2026-12-09", condition="good"
    )
    charges = loan_charges(returned)
    assert charges.billable_days == 8
    assert charges.rental_cents == 2000
    assert charges.deposit_refund_cents == 5000
    assert charges.amount_due_cents == 2250


def test_loan_refusals_and_branch_loan(store: Store) -> None:
    customer = make_customer(store)
    instrument = make_instrument(store, customer.id)
    with pytest.raises(ValidationError):
        create_loan(
            store,
            actor=ACTOR,
            code="LOAN-X",
            instrument_id=instrument.id,
            rate_kind="daily",
            rate_cents=100,
            starts_on="2026-12-01",
            due_on="2026-12-05",
        )
    branch = create_branch(store, actor=ACTOR, code="BR-1", name="North")
    loan = create_loan(
        store,
        actor=ACTOR,
        code="LOAN-B",
        instrument_id=instrument.id,
        branch_id=branch.id,
        rate_kind="daily",
        rate_cents=100,
        starts_on="2026-12-01",
        due_on="2026-12-05",
    )
    with pytest.raises(ConflictError):
        create_loan(
            store,
            actor=ACTOR,
            code="LOAN-C",
            instrument_id=instrument.id,
            customer_id=customer.id,
            rate_kind="daily",
            rate_cents=100,
            starts_on="2026-12-02",
            due_on="2026-12-06",
        )
    checkout_loan(store, actor=ACTOR, loan_id=loan.id, checked_out_on="2026-12-01")
    with pytest.raises(ValidationError):
        return_loan(
            store,
            actor=ACTOR,
            loan_id=loan.id,
            returned_on="2026-12-03",
            condition="lost",
        )
    return_loan(store, actor=ACTOR, loan_id=loan.id, returned_on="2026-12-03", condition="good")
    with pytest.raises(BlockedError):
        invoice_loan(store, actor=ACTOR, loan_id=loan.id, number="INV-B")
    assert [row.status for row in loan_summary(store)] == ["returned"]
    assert len(list_loans(store, branch_id=branch.id)) == 1


def test_cancel_releases_instrument(store: Store) -> None:
    loan_id = _loan(store, code="LOAN-CX")
    cancelled = cancel_loan(store, actor=ACTOR, loan_id=loan_id)
    assert cancelled.status == "cancelled"
    assert cancelled.deposit_status == "refunded"
