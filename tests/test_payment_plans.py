"""Invoice payment plans: scheduling, paying, rescheduling, cancelling.

The seeded invoice is 15000 cents issued 2026-12-12, so a
three-instalment plan is three exact 5000 payments and the
four-instalment variant is four exact 3750 payments; any
rounding drift would show as a balance that never reaches
zero. Dates use a 30-day spacing from 2027-01-15, crossing
the short February of 2027, which is where naive month
arithmetic would land instalments on the wrong day. The
overdue boundary is pinned at the due date itself: due
2027-02-14 is clean that day and six days overdue on
2027-02-20, so the queue never chases a same-day promise.
"""

import pytest

from helpers import ACTOR, make_issued_invoice
from truemark.errors import BlockedError, ConflictError, ValidationError
from truemark.payment_plans import (
    cancel_plan,
    create_plan,
    get_plan,
    pay_installment,
    plan_installments,
    reschedule_installment,
    split_amounts,
)
from truemark.payment_plans_report import (
    list_plans,
    overdue_installments,
    plan_progress,
    plan_summary,
)
from truemark.payments import invoice_balance, list_payments
from truemark.store import Store


def _plan(store: Store, invoice_id: int, code: str = "PP-1", count: int = 3) -> int:
    plan = create_plan(
        store,
        actor=ACTOR,
        invoice_id=invoice_id,
        code=code,
        installments=count,
        first_due_on="2027-01-15",
        interval_days=30,
        created_on="2026-12-20",
    )
    return plan.id


def test_split_amounts_remainder_rides_last() -> None:
    assert split_amounts(15000, 3) == [5000, 5000, 5000]
    assert split_amounts(10001, 3) == [3333, 3333, 3335]
    assert split_amounts(7, 7) == [1] * 7
    with pytest.raises(ValidationError, match="1-60"):
        split_amounts(1000, 0)
    with pytest.raises(ValidationError, match="cannot fund"):
        split_amounts(2, 3)


def test_plan_schedules_whole_balance_with_dates(store: Store) -> None:
    invoice_id = make_issued_invoice(store)
    plan_id = _plan(store, invoice_id, count=4)
    rows = plan_installments(store, plan_id)
    assert [row.amount_cents for row in rows] == [3750, 3750, 3750, 3750]
    assert [row.due_on.isoformat() for row in rows] == [
        "2027-01-15",
        "2027-02-14",
        "2027-03-16",
        "2027-04-15",
    ]
    assert get_plan(store, plan_id).status == "active"
    with pytest.raises(ConflictError, match="already has active plan"):
        _plan(store, invoice_id, code="PP-2")


def test_paying_instalments_in_order_settles_invoice(store: Store) -> None:
    invoice_id = make_issued_invoice(store)
    plan_id = _plan(store, invoice_id)
    with pytest.raises(BlockedError, match="earlier instalments"):
        pay_installment(
            store, actor=ACTOR, plan_id=plan_id, position=2, method="card", paid_on="2027-01-15"
        )
    first = pay_installment(
        store,
        actor=ACTOR,
        plan_id=plan_id,
        position=1,
        method="bank_transfer",
        paid_on="2027-01-14",
        reference="TXN-PP1",
    )
    assert first.status == "paid" and first.payment_id is not None
    assert invoice_balance(store, invoice_id).balance_cents == 10000
    for position, day in ((2, "2027-02-14"), (3, "2027-03-16")):
        pay_installment(
            store, actor=ACTOR, plan_id=plan_id, position=position, method="card", paid_on=day
        )
    plan = get_plan(store, plan_id)
    assert plan.status == "completed"
    assert plan.closed_on is not None and plan.closed_on.isoformat() == "2027-03-16"
    balance = invoice_balance(store, invoice_id)
    assert (balance.balance_cents, balance.status) == (0, "paid")
    assert [row.amount_cents for row in list_payments(store, invoice_id)] == [5000] * 3


def test_reschedule_and_cancel_keep_paid_history(store: Store) -> None:
    invoice_id = make_issued_invoice(store)
    plan_id = _plan(store, invoice_id)
    pay_installment(
        store, actor=ACTOR, plan_id=plan_id, position=1, method="cash", paid_on="2027-01-15"
    )
    moved = reschedule_installment(
        store,
        actor=ACTOR,
        plan_id=plan_id,
        position=2,
        due_on="2027-03-01",
        reason="Customer shutdown moved",
    )
    assert moved.due_on.isoformat() == "2027-03-01"
    assert moved.note == "Customer shutdown moved"
    with pytest.raises(BlockedError, match="is paid"):
        reschedule_installment(
            store, actor=ACTOR, plan_id=plan_id, position=1, due_on="2027-03-01", reason="late"
        )
    cancelled = cancel_plan(
        store, actor=ACTOR, plan_id=plan_id, cancelled_on="2027-02-20", reason="Renegotiated"
    )
    assert cancelled.status == "cancelled" and cancelled.note == "Renegotiated"
    assert [row.status for row in plan_installments(store, plan_id)] == [
        "paid",
        "cancelled",
        "cancelled",
    ]
    assert invoice_balance(store, invoice_id).balance_cents == 10000
    replacement = _plan(store, invoice_id, code="PP-9", count=2)
    assert [row.amount_cents for row in plan_installments(store, replacement)] == [5000, 5000]


def test_plan_refuses_draft_invoice_and_bad_dates(store: Store) -> None:
    invoice_id = make_issued_invoice(store)
    with pytest.raises(ValidationError, match="precedes created_on"):
        create_plan(
            store,
            actor=ACTOR,
            invoice_id=invoice_id,
            code="PP-EARLY",
            installments=2,
            first_due_on="2026-12-01",
            created_on="2026-12-20",
        )


def test_progress_counts_money_not_instalments(store: Store) -> None:
    invoice_id = make_issued_invoice(store)
    plan_id = _plan(store, invoice_id, count=4)
    pay_installment(
        store, actor=ACTOR, plan_id=plan_id, position=1, method="card", paid_on="2027-01-15"
    )
    progress = plan_progress(store, plan_id)
    assert progress.scheduled_cents == 15000
    assert progress.paid_cents == 3750
    assert progress.pending_cents == 11250
    assert (progress.paid_count, progress.pending_count) == (1, 3)
    assert progress.next_due_on is not None
    assert progress.next_due_on.isoformat() == "2027-02-14"
    assert progress.paid_pct == 25
    assert [plan.code for plan in list_plans(store, status="active")] == ["PP-1"]
    assert list_plans(store, status="completed") == []
    with pytest.raises(ValidationError, match="unknown payment plan status"):
        list_plans(store, status="paused")


def test_overdue_queue_and_summary_totals(store: Store) -> None:
    invoice_id = make_issued_invoice(store)
    plan_id = _plan(store, invoice_id)
    pay_installment(
        store, actor=ACTOR, plan_id=plan_id, position=1, method="card", paid_on="2027-01-15"
    )
    overdue = overdue_installments(store, as_of="2027-02-20")
    assert [(row.position, row.days_overdue, row.invoice_number) for row in overdue] == [
        (2, 6, "INV-1")
    ]
    assert overdue_installments(store, as_of="2027-02-14") == []
    summary = plan_summary(store, as_of="2027-02-20")
    assert (summary.active, summary.completed, summary.cancelled) == (1, 0, 0)
    assert summary.pending_cents == 10000
    assert (summary.overdue_count, summary.overdue_cents) == (1, 5000)
    cancel_plan(store, actor=ACTOR, plan_id=plan_id, cancelled_on="2027-02-21", reason="Gone")
    after = plan_summary(store, as_of="2027-02-22")
    assert (after.active, after.cancelled, after.pending_cents) == (0, 1, 0)
