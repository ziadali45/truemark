"""Supplier evaluation for subcontracted calibration laboratories.

Externally provided calibration is evaluated on evidence, not
impression: each evaluation scores quality, turnaround,
communication and price for a period, counts the subcontract
orders actually returned in that period (late against promise,
failed on result), and derives an outcome from the weighted
score. The outcome updates the supplier's approval standing in
the same transaction, so a suspended supplier cannot quietly
keep receiving work under a stale approval.
"""

from datetime import date
from decimal import Decimal
from typing import NamedTuple

from truemark import records
from truemark.errors import ValidationError
from truemark.store import Store

OUTCOMES = ("approved", "conditional", "suspended", "rejected")
WEIGHTS = {
    "quality": Decimal("0.4"),
    "turnaround": Decimal("0.3"),
    "communication": Decimal("0.2"),
    "price": Decimal("0.1"),
}


class SupplierEvaluation(NamedTuple):
    id: int
    code: str
    subcontractor_id: int
    evaluated_on: date
    evaluated_by: str
    period_start: date
    period_end: date
    quality_score: int
    turnaround_score: int
    communication_score: int
    price_score: int
    overall_score: Decimal
    outcome: str
    orders_considered: int
    late_orders: int
    failed_orders: int
    findings: str
    next_evaluation_on: date | None


EVALUATION_COLUMNS = (
    "id, code, subcontractor_id, evaluated_on, evaluated_by, period_start, period_end, "
    "quality_score, turnaround_score, communication_score, price_score, overall_score, "
    "outcome, orders_considered, late_orders, failed_orders, findings, next_evaluation_on"
)


def score_value(name: str, value: int) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or not 1 <= value <= 5:
        raise ValidationError(f"{name} score must be an integer between 1 and 5")
    return value


def overall_score(quality: int, turnaround: int, communication: int, price: int) -> Decimal:
    """Weighted score; quality dominates because results are the product."""
    total = (
        WEIGHTS["quality"] * quality
        + WEIGHTS["turnaround"] * turnaround
        + WEIGHTS["communication"] * communication
        + WEIGHTS["price"] * price
    )
    return total.quantize(Decimal("0.01"))


def outcome_for(score: Decimal, *, failed_orders: int) -> str:
    """Map a weighted score to an approval outcome.

    Any failed order caps the outcome at conditional however good
    the scores look: a laboratory that returned a failing result
    is not unconditionally approved until a clean period follows.
    """
    if score >= Decimal("4.00"):
        outcome = "approved"
    elif score >= Decimal("3.00"):
        outcome = "conditional"
    elif score >= Decimal("2.00"):
        outcome = "suspended"
    else:
        outcome = "rejected"
    if failed_orders and outcome == "approved":
        return "conditional"
    return outcome


def get_evaluation(store: Store, evaluation_id: int) -> SupplierEvaluation:
    return records.get_record(
        store,
        SupplierEvaluation,
        "supplier_evaluations",
        EVALUATION_COLUMNS,
        evaluation_id,
        "supplier evaluation",
    )


def list_evaluations(
    store: Store,
    *,
    subcontractor_id: int | None = None,
    outcome: str | None = None,
    limit: int | None = None,
    offset: int = 0,
) -> list[SupplierEvaluation]:
    records.validate_status("supplier evaluation", outcome, OUTCOMES)
    filters = [("subcontractor_id", subcontractor_id), ("outcome", outcome)]
    return records.list_filtered(
        store,
        SupplierEvaluation,
        "supplier_evaluations",
        EVALUATION_COLUMNS,
        filters,
        "evaluated_on DESC, code",
        page=(limit, offset),
    )
