"""Payment-plan reporting: progress, overdue instalments, totals.

The overdue list is the credit controller's morning queue:
pending instalments of active plans whose date has passed,
oldest promise first, with the invoice number attached so
the call starts from the document the customer recognises.
Progress counts money, not instalments, because a plan with
the large final instalment outstanding is not nearly done
just because the small early ones were paid.
"""

from datetime import date
from typing import NamedTuple

from truemark import records
from truemark.dates import parse_date
from truemark.payment_plans import (
    _PLAN_COLUMNS,
    PLAN_STATUSES,
    PaymentPlan,
    get_plan,
    plan_installments,
)
from truemark.store import Store


def list_plans(
    store: Store, *, status: str | None = None, limit: int | None = None, offset: int = 0
) -> list[PaymentPlan]:
    """Plans by creation date, optionally one status only."""
    records.validate_status("payment plan", status, PLAN_STATUSES)
    filters = [("status", status)]
    order = "created_on, code"
    table = "invoice_payment_plans"
    return records.list_filtered(
        store, PaymentPlan, table, _PLAN_COLUMNS, filters, order, page=(limit, offset)
    )


class PlanProgress(NamedTuple):
    plan_id: int
    code: str
    invoice_id: int
    status: str
    scheduled_cents: int
    paid_cents: int
    pending_cents: int
    paid_count: int
    pending_count: int
    next_due_on: date | None
    paid_pct: int


def plan_progress(store: Store, plan_id: int) -> PlanProgress:
    """Money-weighted progress of one plan and its next due date."""
    plan = get_plan(store, plan_id)
    rows = plan_installments(store, plan_id)
    paid_rows = [row for row in rows if row.status == "paid"]
    pending_rows = [row for row in rows if row.status == "pending"]
    scheduled = sum(row.amount_cents for row in rows if row.status != "cancelled")
    paid_total = sum(row.amount_cents for row in paid_rows)
    return PlanProgress(
        plan_id=plan.id,
        code=plan.code,
        invoice_id=plan.invoice_id,
        status=plan.status,
        scheduled_cents=scheduled,
        paid_cents=paid_total,
        pending_cents=sum(row.amount_cents for row in pending_rows),
        paid_count=len(paid_rows),
        pending_count=len(pending_rows),
        next_due_on=min((row.due_on for row in pending_rows), default=None),
        paid_pct=(100 * paid_total // scheduled) if scheduled else 100,
    )


class OverdueInstallment(NamedTuple):
    plan_id: int
    code: str
    invoice_number: str
    position: int
    due_on: date
    amount_cents: int
    days_overdue: int


def overdue_installments(store: Store, *, as_of: str) -> list[OverdueInstallment]:
    """Pending instalments past due on active plans, oldest first.

    An instalment due today is not overdue: the customer
    has until the end of the promised day, and chasing it
    in the morning queue would burn goodwill for nothing.
    Cancelled plans never appear, however old their dates.
    """
    day = parse_date("as_of", as_of)
    return records.list_records(
        store,
        OverdueInstallment,
        "SELECT p.id AS plan_id, p.code, i.number AS invoice_number, n.position,"
        " n.due_on, n.amount_cents,"
        " CAST(julianday(?) - julianday(n.due_on) AS INTEGER) AS days_overdue"
        " FROM payment_plan_installments n"
        " JOIN invoice_payment_plans p ON p.id = n.plan_id AND p.status = 'active'"
        " JOIN invoices i ON i.id = p.invoice_id"
        " WHERE n.status = 'pending' AND n.due_on < ?"
        " ORDER BY n.due_on, p.code, n.position",
        (day.isoformat(), day.isoformat()),
    )


class PlanSummary(NamedTuple):
    as_of: date
    active: int
    completed: int
    cancelled: int
    pending_cents: int
    overdue_count: int
    overdue_cents: int


def plan_summary(store: Store, *, as_of: str) -> PlanSummary:
    """Register totals: plan counts, money pending, money overdue.

    Pending money counts only active plans: a cancelled
    schedule's unpaid instalments are no longer expected
    receipts, and including them would flatter the forecast
    the summary feeds. Overdue money is the subset already
    past its promised date on the as-of day.
    """
    day = parse_date("as_of", as_of)
    plans = list_plans(store)
    overdue = overdue_installments(store, as_of=as_of)
    pending_sql = (
        "SELECT COALESCE(SUM(n.amount_cents), 0) AS total FROM payment_plan_installments n"
        " JOIN invoice_payment_plans p ON p.id = n.plan_id AND p.status = 'active'"
        " WHERE n.status = 'pending'"
    )
    pending_row = store.query_one(pending_sql, ())
    counts = {name: sum(1 for plan in plans if plan.status == name) for name in PLAN_STATUSES}
    pending_total = int(pending_row["total"]) if pending_row else 0
    overdue_total = sum(row.amount_cents for row in overdue)
    return PlanSummary(
        as_of=day,
        active=counts["active"],
        completed=counts["completed"],
        cancelled=counts["cancelled"],
        pending_cents=pending_total,
        overdue_count=len(overdue),
        overdue_cents=overdue_total,
    )
