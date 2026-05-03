"""Invoice payment plans: an agreed instalment schedule for a balance.

A plan splits the open balance of an issued invoice into dated
instalments that sum exactly to that balance — the remainder
cents ride on the final instalment, never rounded away. One
active plan per invoice: renegotiating means cancelling the old
schedule first, so two promises never compete. Paying an
instalment records a real payment against the invoice in the
same transaction, so the plan and the ledger cannot drift.
"""

from datetime import date, timedelta
from typing import NamedTuple

from truemark import records, validation
from truemark.dates import parse_date
from truemark.errors import BlockedError, ConflictError, ValidationError
from truemark.payments import invoice_balance
from truemark.store import Store

_PLAN_COLUMNS = "id, code, invoice_id, status, created_on, created_by, closed_on, note"
_INST_COLUMNS = "id, plan_id, position, due_on, amount_cents, status, payment_id, paid_on, note"
PLAN_STATUSES = ("active", "completed", "cancelled")


class PaymentPlan(NamedTuple):
    id: int
    code: str
    invoice_id: int
    status: str
    created_on: date
    created_by: str
    closed_on: date | None
    note: str


class PlanInstallment(NamedTuple):
    id: int
    plan_id: int
    position: int
    due_on: date
    amount_cents: int
    status: str
    payment_id: int | None
    paid_on: date | None
    note: str


def split_amounts(total_cents: int, count: int) -> list[int]:
    """Equal instalments summing to the total; remainder on the last."""
    if count < 1 or count > 60:
        raise ValidationError(f"installment count must be 1-60, got {count}")
    if total_cents < count:
        raise ValidationError(f"balance {total_cents} cannot fund {count} positive instalments")
    share, remainder = divmod(total_cents, count)
    return [share] * (count - 1) + [share + remainder]


def get_plan(store: Store, plan_id: int) -> PaymentPlan:
    return records.get_record(
        store, PaymentPlan, "invoice_payment_plans", _PLAN_COLUMNS, plan_id, "payment plan"
    )


def plan_installments(store: Store, plan_id: int) -> list[PlanInstallment]:
    get_plan(store, plan_id)
    return records.list_filtered(
        store,
        PlanInstallment,
        "payment_plan_installments",
        _INST_COLUMNS,
        [("plan_id", plan_id)],
        "position",
    )


def create_plan(
    store: Store,
    *,
    actor: str,
    invoice_id: int,
    code: str,
    installments: int,
    first_due_on: str,
    interval_days: int = 30,
    created_on: str,
    note: str | None = None,
) -> PaymentPlan:
    """Schedule the invoice's whole open balance in instalments."""
    cleaned_code = validation.require_code("code", code)
    first_due = parse_date("first_due_on", first_due_on)
    created = parse_date("created_on", created_on)
    if first_due < created:
        raise ValidationError(f"first_due_on {first_due} precedes created_on {created}")
    spacing = validation.require_positive_int("interval_days", interval_days, maximum=366)
    cleaned_note = validation.optional_text("note", note)
    with store.mutation(actor) as actor:
        balance = invoice_balance(store, invoice_id)
        if balance.status != "issued":
            raise BlockedError(
                f"invoice {balance.number} is {balance.status}; plans need an issued invoice"
            )
        if balance.balance_cents <= 0:
            raise BlockedError(f"invoice {balance.number} has no open balance to schedule")
        amounts = split_amounts(balance.balance_cents, installments)
        records.ensure_unique_code(store, "invoice_payment_plans", cleaned_code, "payment plan")
        active = store.query_one(
            "SELECT code FROM invoice_payment_plans WHERE invoice_id = ? AND status = 'active'",
            (invoice_id,),
        )
        if active is not None:
            raise ConflictError(
                f"invoice {balance.number} already has active plan {active['code']}"
            )
        plan_id = records.insert_fields(
            store,
            "invoice_payment_plans",
            {
                "code": cleaned_code,
                "invoice_id": invoice_id,
                "created_on": created.isoformat(),
                "created_by": actor,
                "note": cleaned_note,
            },
        )
        for position, amount in enumerate(amounts, start=1):
            due = first_due + timedelta(days=spacing * (position - 1))
            records.insert_fields(
                store,
                "payment_plan_installments",
                {
                    "plan_id": plan_id,
                    "position": position,
                    "due_on": due.isoformat(),
                    "amount_cents": amount,
                },
            )
        detail = f"{cleaned_code}:{balance.number}:{len(amounts)}x{balance.balance_cents}"
        records.audit_change(store, actor, "payment_plan.create", "invoice", invoice_id, detail)
    return get_plan(store, plan_id)
