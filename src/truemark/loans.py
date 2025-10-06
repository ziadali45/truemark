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
from truemark.branches import require_active_branch
from truemark.customers import get_customer
from truemark.dates import parse_date
from truemark.errors import BlockedError, ConflictError, ValidationError
from truemark.instruments import get_instrument
from truemark.money import require_cents
from truemark.specs import InstrumentStatus
from truemark.store import Store
from truemark.validation import optional_text, require_choice, require_code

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


def create_loan(
    store: Store,
    *,
    actor: str,
    code: str,
    instrument_id: int,
    customer_id: int | None = None,
    branch_id: int | None = None,
    rate_kind: str,
    rate_cents: int,
    starts_on: str,
    due_on: str,
    overdue_rate_cents: int = 0,
    deposit_cents: int = 0,
    note: str | None = None,
) -> InstrumentLoan:
    cleaned = require_code("code", code)
    kind = require_choice("rate_kind", rate_kind, RATE_KINDS)
    starts = parse_date("starts_on", starts_on)
    due = parse_date("due_on", due_on)
    if due <= starts:
        raise ValidationError("due_on must be after starts_on")
    if (customer_id is None) == (branch_id is None):
        raise ValidationError("exactly one of customer_id and branch_id is required")
    with store.mutation(actor) as actor:
        instrument = get_instrument(store, instrument_id)
        if instrument.status is not InstrumentStatus.ACTIVE:
            raise BlockedError(f"instrument {instrument.code} is {instrument.status.value}")
        if customer_id is not None and not get_customer(store, customer_id).active:
            raise BlockedError("customer is inactive")
        if branch_id is not None:
            require_active_branch(store, branch_id)
        open_loan = store.query_one(
            "SELECT code FROM instrument_loans WHERE instrument_id = ?"
            " AND status IN ('reserved', 'active')",
            (instrument_id,),
        )
        if open_loan is not None:
            raise ConflictError(f"instrument {instrument.code} already on loan {open_loan['code']}")
        loan_id = records.create_coded(
            store,
            actor,
            "instrument_loans",
            "instrument loan",
            "instrument_loan",
            cleaned,
            {
                "instrument_id": instrument_id,
                "customer_id": customer_id,
                "branch_id": branch_id,
                "rate_kind": kind,
                "rate_cents": require_cents("rate", rate_cents),
                "overdue_rate_cents": require_cents("overdue_rate", overdue_rate_cents),
                "deposit_cents": require_cents("deposit", deposit_cents),
                "starts_on": starts.isoformat(),
                "due_on": due.isoformat(),
                "created_by": actor,
                "note": optional_text("note", note),
            },
        )
    return get_loan(store, loan_id)


def _transition(
    store: Store, actor: str, loan_id: int, expected: str, verb: str, fields: dict[str, object]
) -> InstrumentLoan:
    with store.mutation(actor) as actor:
        loan = get_loan(store, loan_id)
        records.require_status("instrument loan", loan.code, loan.status, expected)
        records.update_fields(store, "instrument_loans", loan_id, fields)
        records.audit_change(
            store, actor, f"instrument_loan.{verb}", "instrument_loan", loan_id, loan.code
        )
    return get_loan(store, loan_id)


def checkout_loan(store: Store, *, actor: str, loan_id: int, checked_out_on: str) -> InstrumentLoan:
    loan = get_loan(store, loan_id)
    day = parse_date("checked_out_on", checked_out_on)
    if day < loan.starts_on:
        raise ValidationError("checked_out_on must not be before starts_on")
    fields: dict[str, object] = {"status": "active", "checked_out_on": day.isoformat()}
    return _transition(store, actor, loan_id, "reserved", "checkout", fields)


def cancel_loan(store: Store, *, actor: str, loan_id: int) -> InstrumentLoan:
    fields: dict[str, object] = {"status": "cancelled", "deposit_status": "refunded"}
    return _transition(store, actor, loan_id, "reserved", "cancel", fields)


def return_loan(
    store: Store,
    *,
    actor: str,
    loan_id: int,
    returned_on: str,
    condition: str,
    damage_cents: int = 0,
) -> InstrumentLoan:
    """Return an active loan; good condition refunds the deposit,
    damage or loss applies it against the charges."""
    loan = get_loan(store, loan_id)
    condition = require_choice("condition", condition, CONDITIONS)
    damage = require_cents("damage", damage_cents)
    day = parse_date("returned_on", returned_on)
    if loan.checked_out_on is not None and day < loan.checked_out_on:
        raise ValidationError("returned_on must not be before checkout")
    if condition == "good" and damage:
        raise ValidationError("damage_cents requires a damaged or lost condition")
    if condition == "lost" and not damage:
        raise ValidationError("a lost instrument requires a replacement charge")
    fields: dict[str, object] = {
        "status": "returned",
        "returned_on": day.isoformat(),
        "return_condition": condition,
        "damage_cents": damage,
        "deposit_status": "refunded" if condition == "good" else "applied",
    }
    return _transition(store, actor, loan_id, "active", "return", fields)


def list_loans(
    store: Store,
    *,
    status: str | None = None,
    customer_id: int | None = None,
    branch_id: int | None = None,
    limit: int | None = None,
    offset: int = 0,
) -> list[InstrumentLoan]:
    records.validate_status("instrument loan", status, STATUSES)
    filters = [("status", status), ("customer_id", customer_id), ("branch_id", branch_id)]
    return records.list_filtered(
        store,
        InstrumentLoan,
        "instrument_loans",
        LOAN_COLUMNS,
        filters,
        "starts_on, code",
        page=(limit, offset),
    )
