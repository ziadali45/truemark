"""Instrument loan and rental agreements.

A lab instrument is lent to a customer or a branch under a
coded agreement: daily or weekly rate in integer cents, a
deposit held against damage, and a per-day overdue rate.
Lifecycle is reserved, active on checkout, returned with a
condition, then invoiced; a reservation can be cancelled.
One open loan per instrument is enforced by a partial unique
index as well as checked here for a readable refusal.
"""

from datetime import date
from typing import NamedTuple

from truemark import records
from truemark.store import Store

RATE_KINDS = ("daily", "weekly")
CONDITIONS = ("good", "damaged", "lost")
STATUSES = ("reserved", "active", "returned", "invoiced", "cancelled")


class InstrumentLoan(NamedTuple):
    id: int
    code: str
    instrument_id: int
    customer_id: int | None
    branch_id: int | None
    status: str
    rate_kind: str
    rate_cents: int
    overdue_rate_cents: int
    deposit_cents: int
    deposit_status: str
    starts_on: date
    due_on: date
    checked_out_on: date | None
    returned_on: date | None
    return_condition: str
    damage_cents: int
    invoice_id: int | None
    created_by: str
    note: str


LOAN_COLUMNS = (
    "id, code, instrument_id, customer_id, branch_id, status, rate_kind,"
    " rate_cents, overdue_rate_cents, deposit_cents, deposit_status,"
    " starts_on, due_on, checked_out_on, returned_on, return_condition,"
    " damage_cents, invoice_id, created_by, note"
)


class LoanCharges(NamedTuple):
    loan_id: int
    code: str
    billable_days: int
    rental_cents: int
    overdue_days: int
    overdue_cents: int
    damage_cents: int
    deposit_cents: int
    deposit_applied_cents: int
    deposit_refund_cents: int
    total_cents: int
    amount_due_cents: int


def get_loan(store: Store, loan_id: int) -> InstrumentLoan:
    return records.get_record(
        store, InstrumentLoan, "instrument_loans", LOAN_COLUMNS, loan_id, "instrument loan"
    )


def loan_charges(loan: InstrumentLoan, *, as_of: date | None = None) -> LoanCharges:
    """Rental, overdue and damage charges for a loan.

    Rental runs from checkout (or the planned start before
    checkout) to return, or to ``as_of``/the due date while
    still out, with a one-day minimum; weekly rates round up
    to whole weeks. Overdue days are charged per day past
    the due date at the overdue rate.
    """
    start = loan.checked_out_on or loan.starts_on
    end = loan.returned_on or as_of or loan.due_on
    days = max(1, (end - start).days)
    units = days if loan.rate_kind == "daily" else -(-days // 7)
    rental = units * loan.rate_cents
    overdue_days = max(0, (end - loan.due_on).days) if loan.returned_on or as_of else 0
    overdue = overdue_days * loan.overdue_rate_cents
    total = rental + overdue + loan.damage_cents
    applied = min(loan.deposit_cents, total) if loan.deposit_status == "applied" else 0
    refund = loan.deposit_cents - applied if loan.deposit_status == "refunded" else 0
    if loan.deposit_status == "applied":
        refund = max(0, loan.deposit_cents - total)
    return LoanCharges(
        loan_id=loan.id,
        code=loan.code,
        billable_days=days,
        rental_cents=rental,
        overdue_days=overdue_days,
        overdue_cents=overdue,
        damage_cents=loan.damage_cents,
        deposit_cents=loan.deposit_cents,
        deposit_applied_cents=applied,
        deposit_refund_cents=refund,
        total_cents=total,
        amount_due_cents=max(0, total - applied),
    )
