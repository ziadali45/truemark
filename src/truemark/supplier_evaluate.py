"""Recording a supplier evaluation and updating approval standing."""

from datetime import date, timedelta

from truemark import records
from truemark.dates import parse_date
from truemark.errors import ValidationError
from truemark.store import Store
from truemark.subcontract import get_subcontractor
from truemark.supplier_evaluation import (
    SupplierEvaluation,
    get_evaluation,
    outcome_for,
    overall_score,
    score_value,
)
from truemark.validation import optional_text, require_code


def _order_evidence(
    store: Store, subcontractor_id: int, start: date, end: date
) -> tuple[int, int, int]:
    """Returned orders in the period: total, late against promise, failed."""
    row = records.require_row(
        store,
        "SELECT COUNT(*) AS total,"
        " SUM(CASE WHEN promised_on IS NOT NULL AND returned_on > promised_on"
        " THEN 1 ELSE 0 END) AS late,"
        " SUM(CASE WHEN result = 'fail' THEN 1 ELSE 0 END) AS failed"
        " FROM subcontract_orders WHERE subcontractor_id = ?"
        " AND status = 'returned' AND returned_on BETWEEN ? AND ?",
        (subcontractor_id, start.isoformat(), end.isoformat()),
        "supplier evidence query returned no row",
    )
    return int(row["total"]), int(row["late"] or 0), int(row["failed"] or 0)


def _set_approval(
    store: Store,
    *,
    actor: str,
    subcontractor_id: int,
    status: str,
    approved_until: date | None,
    conditions: str,
    on: date,
) -> None:
    fields = {
        "status": status,
        "approved_until": approved_until.isoformat() if approved_until else None,
        "conditions": conditions,
        "updated_on": on.isoformat(),
        "updated_by": actor,
    }
    existing = store.query_one(
        "SELECT id FROM supplier_approvals WHERE subcontractor_id = ?", (subcontractor_id,)
    )
    if existing is None:
        records.insert_fields(
            store, "supplier_approvals", {"subcontractor_id": subcontractor_id, **fields}
        )
    else:
        records.update_fields(store, "supplier_approvals", int(existing["id"]), fields)


def evaluate_supplier(
    store: Store,
    *,
    actor: str,
    code: str,
    subcontractor_id: int,
    evaluated_on: str,
    period_start: str,
    period_end: str,
    quality_score: int,
    turnaround_score: int,
    communication_score: int,
    price_score: int,
    findings: str | None = None,
    conditions: str | None = None,
) -> SupplierEvaluation:
    cleaned = require_code("code", code)
    day = parse_date("evaluated_on", evaluated_on)
    start = parse_date("period_start", period_start)
    end = parse_date("period_end", period_end)
    if end < start:
        raise ValidationError("period_end must not be before period_start")
    scores = [
        score_value("quality", quality_score),
        score_value("turnaround", turnaround_score),
        score_value("communication", communication_score),
        score_value("price", price_score),
    ]
    weighted = overall_score(*scores)
    next_due = day + timedelta(days=365)
    with store.mutation(actor) as actor:
        supplier = get_subcontractor(store, subcontractor_id)
        total, late, failed = _order_evidence(store, subcontractor_id, start, end)
        outcome = outcome_for(weighted, failed_orders=failed)
        evaluation_id = records.create_coded(
            store,
            actor,
            "supplier_evaluations",
            "supplier evaluation",
            "supplier_evaluation",
            cleaned,
            {
                "subcontractor_id": subcontractor_id,
                "evaluated_on": day.isoformat(),
                "evaluated_by": actor,
                "period_start": start.isoformat(),
                "period_end": end.isoformat(),
                "quality_score": scores[0],
                "turnaround_score": scores[1],
                "communication_score": scores[2],
                "price_score": scores[3],
                "overall_score": str(weighted),
                "outcome": outcome,
                "orders_considered": total,
                "late_orders": late,
                "failed_orders": failed,
                "findings": optional_text("findings", findings),
                "next_evaluation_on": next_due.isoformat(),
            },
        )
        _set_approval(
            store,
            actor=actor,
            subcontractor_id=subcontractor_id,
            status=outcome,
            approved_until=next_due if outcome in ("approved", "conditional") else None,
            conditions=optional_text("conditions", conditions),
            on=day,
        )
        records.audit_change(
            store, actor, f"supplier.{outcome}", "subcontractor", supplier.id, cleaned
        )
    return get_evaluation(store, evaluation_id)
