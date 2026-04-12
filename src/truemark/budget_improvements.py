"""Budget improvement tracking driven by sensitivity ranking.

A sensitivity report says which component dominates a procedure's
uncertainty budget; this module turns that finding into tracked
work. Opening an improvement snapshots the component's estimate,
its variance share, the expanded uncertainty and the leverage of
halving it, so later progress is measured against the figures that
justified the effort rather than against memory. Progress entries
recompute the live budget and record where the component now
stands; completion is refused until the live estimate actually
meets the target, so closing an improvement means the budget
moved, not that somebody felt optimistic.
"""

from datetime import date
from decimal import Decimal
from typing import NamedTuple

from truemark import records
from truemark.budgets import list_components, procedure_budget
from truemark.errors import ValidationError
from truemark.store import Store
from truemark.uncertainty_sensitivity import improvement_leverage, sensitivity_report

_COLUMNS = (
    "id, code, procedure_id, component_name, owner, status, baseline_estimate,"
    " baseline_share_pct, baseline_expanded, leverage_pct, target_estimate,"
    " opened_on, due_on, closed_on, outcome_note, opened_by"
)
_UPDATE_COLUMNS = (
    "id, improvement_id, recorded_on, recorded_by, component_estimate, share_pct, expanded, note"
)
OPEN_STATUSES = ("open", "in_progress")


class BudgetImprovement(NamedTuple):
    id: int
    code: str
    procedure_id: int
    component_name: str
    owner: str
    status: str
    baseline_estimate: Decimal
    baseline_share_pct: Decimal
    baseline_expanded: Decimal
    leverage_pct: Decimal
    target_estimate: Decimal
    opened_on: date
    due_on: date
    closed_on: date | None
    outcome_note: str
    opened_by: str

    @property
    def is_open(self) -> bool:
        return self.status in OPEN_STATUSES


class ImprovementUpdate(NamedTuple):
    id: int
    improvement_id: int
    recorded_on: date
    recorded_by: str
    component_estimate: Decimal
    share_pct: Decimal
    expanded: Decimal
    note: str


def get_improvement(store: Store, improvement_id: int) -> BudgetImprovement:
    return records.get_record(
        store,
        BudgetImprovement,
        "budget_improvements",
        _COLUMNS,
        improvement_id,
        "budget improvement",
    )


def _audit(store: Store, actor: str, action: str, improvement_id: int, detail: str) -> None:
    records.audit_change(
        store, actor, f"budget_improvement.{action}", "budget_improvement", improvement_id, detail
    )


def _snapshot(
    store: Store, procedure_id: int, component_name: str
) -> tuple[Decimal, Decimal, Decimal, Decimal]:
    """(estimate, share %, expanded, leverage %) for one live component."""
    stored = {item.name: item for item in list_components(store, procedure_id)}
    if component_name not in stored:
        raise ValidationError(
            f"procedure {procedure_id} has no uncertainty component {component_name!r}"
        )
    budget = procedure_budget(store, procedure_id)
    report = sensitivity_report(budget.result)
    row = next(item for item in report.rows if item.name == component_name)
    leverage = improvement_leverage(budget.result, name=component_name)
    return stored[component_name].estimate, row.variance_share_pct, budget.result.expanded, leverage
