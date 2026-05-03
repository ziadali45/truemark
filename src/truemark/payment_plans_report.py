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
