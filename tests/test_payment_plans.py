"""Invoice payment plans: scheduling, paying, rescheduling, cancelling."""

import pytest

from helpers import ACTOR, make_issued_invoice
from truemark.errors import BlockedError, ConflictError, ValidationError
from truemark.payment_plans import (
    create_plan,
    get_plan,
    pay_installment,
    plan_installments,
    split_amounts,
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
