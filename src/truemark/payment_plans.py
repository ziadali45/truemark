"""Invoice payment plans: an agreed instalment schedule for a balance.

A plan splits the open balance of an issued invoice into dated
instalments that sum exactly to that balance — the remainder
cents ride on the final instalment, never rounded away. One
active plan per invoice: renegotiating means cancelling the old
schedule first, so two promises never compete. Paying an
instalment records a real payment against the invoice in the
same transaction, so the plan and the ledger cannot drift.

Instalments pay strictly in position order: a customer who
skips March and pays April has not kept the agreement, and
the register should say March is overdue rather than quietly
relabel April's money. A credit note issued mid-plan shrinks
the balance under the schedule; the next instalment then
refuses to overpay, and the operator cancels and re-plans
the smaller balance instead of editing amounts in place.
Rescheduling moves one due date with its reason kept on the
row, because the third moved date is the conversation the
credit controller needs to see. Cancelling never touches
paid instalments: money received stays received, and only
the unkept promise is withdrawn.
"""

from datetime import date, timedelta
from typing import NamedTuple

from truemark import records, validation
from truemark.dates import parse_date
from truemark.errors import BlockedError, ConflictError, ValidationError
from truemark.payments import invoice_balance, record_payment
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


def _require_active_plan(store: Store, plan_id: int) -> PaymentPlan:
    plan = get_plan(store, plan_id)
    if plan.status != "active":
        raise BlockedError(f"payment plan {plan.code} is {plan.status}")
    return plan


def _pending_installment(
    store: Store, plan_id: int, position: int
) -> tuple[PaymentPlan, PlanInstallment]:
    plan = _require_active_plan(store, plan_id)
    for installment in plan_installments(store, plan_id):
        if installment.position == position:
            if installment.status != "pending":
                raise BlockedError(
                    f"instalment {position} of plan {plan.code} is {installment.status}"
                )
            return plan, installment
    raise ValidationError(f"plan {plan.code} has no instalment at position {position}")


def pay_installment(
    store: Store,
    *,
    actor: str,
    plan_id: int,
    position: int,
    method: str,
    paid_on: str,
    reference: str | None = None,
) -> PlanInstallment:
    """Pay the earliest pending instalment; records a real payment."""
    paid = parse_date("paid_on", paid_on)
    with store.mutation(actor) as actor:
        plan, installment = _pending_installment(store, plan_id, position)
        earlier = [
            row.position
            for row in plan_installments(store, plan_id)
            if row.position < position and row.status == "pending"
        ]
        if earlier:
            raise BlockedError(f"earlier instalments still pending: {earlier}")
        if paid < plan.created_on:
            raise ValidationError(f"paid_on {paid} precedes plan creation {plan.created_on}")
        payment = record_payment(
            store,
            actor=actor,
            invoice_id=plan.invoice_id,
            amount_cents=installment.amount_cents,
            method=method,
            received_on=paid.isoformat(),
            reference=reference,
        )
        paid_fields = {"status": "paid", "payment_id": payment.id, "paid_on": paid.isoformat()}
        records.update_fields(store, "payment_plan_installments", installment.id, paid_fields)
        remaining = [row for row in plan_installments(store, plan_id) if row.status == "pending"]
        if not remaining:
            done = {"status": "completed", "closed_on": paid.isoformat()}
            records.update_fields(store, "invoice_payment_plans", plan_id, done)
        detail = f"{plan.code}#{position}:{installment.amount_cents}"
        records.audit_change(store, actor, "payment_plan.pay", "invoice", plan.invoice_id, detail)
    return _pending_or_paid(store, plan_id, position)


def _pending_or_paid(store: Store, plan_id: int, position: int) -> PlanInstallment:
    rows = plan_installments(store, plan_id)
    found = next((row for row in rows if row.position == position), None)
    if found is None:
        raise ValidationError(f"plan {plan_id} has no instalment at position {position}")
    return found


def reschedule_installment(
    store: Store, *, actor: str, plan_id: int, position: int, due_on: str, reason: str
) -> PlanInstallment:
    """Move one pending instalment, keeping the reason on the row.

    Only the date moves; the amount and position stay, so a
    rescheduled plan still sums to the balance it promised.
    Moving a date earlier is allowed when the customer can
    pay sooner — the register records the new promise either
    way, and overdue reporting follows the latest date.
    """
    due = parse_date("due_on", due_on)
    cleaned_reason = validation.require_text("reason", reason, max_length=500)
    with store.mutation(actor) as actor:
        plan, installment = _pending_installment(store, plan_id, position)
        if due < plan.created_on:
            raise ValidationError(f"due_on {due} precedes plan creation {plan.created_on}")
        moved = {"due_on": due.isoformat(), "note": cleaned_reason}
        records.update_fields(store, "payment_plan_installments", installment.id, moved)
        detail = f"{plan.code}#{position} due {due.isoformat()}"
        action = "payment_plan.reschedule"
        records.audit_change(store, actor, action, "invoice", plan.invoice_id, detail)
    return _pending_or_paid(store, plan_id, position)


def cancel_plan(
    store: Store, *, actor: str, plan_id: int, cancelled_on: str, reason: str
) -> PaymentPlan:
    """Cancel an active plan; paid instalments and payments stay.

    Cancellation is the renegotiation path: the old schedule
    is withdrawn with its reason, then a fresh plan can be
    created against whatever balance remains that day.
    """
    cancelled = parse_date("cancelled_on", cancelled_on)
    reason_text = validation.require_text("reason", reason, max_length=500)
    with store.mutation(actor) as actor:
        plan = _require_active_plan(store, plan_id)
        if cancelled < plan.created_on:
            raise ValidationError(
                f"cancelled_on {cancelled} precedes plan creation {plan.created_on}"
            )
        for installment in plan_installments(store, plan_id):
            if installment.status == "pending":
                dropped = {"status": "cancelled"}
                records.update_fields(store, "payment_plan_installments", installment.id, dropped)
        closed = {"status": "cancelled", "closed_on": cancelled.isoformat(), "note": reason_text}
        records.update_fields(store, "invoice_payment_plans", plan_id, closed)
        records.audit_change(
            store, actor, "payment_plan.cancel", "invoice", plan.invoice_id, reason_text
        )
    return get_plan(store, plan_id)
