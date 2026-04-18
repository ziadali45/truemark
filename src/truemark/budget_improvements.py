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
from truemark.dates import parse_date
from truemark.errors import BlockedError, ConflictError, ValidationError
from truemark.store import Store
from truemark.uncertainty_sensitivity import improvement_leverage, sensitivity_report
from truemark.validation import (
    decimal_text,
    optional_text,
    parse_non_negative_decimal,
    require_code,
    require_text,
)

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


def open_improvement(
    store: Store,
    *,
    actor: str,
    code: str,
    procedure_id: int,
    component_name: str,
    owner: str,
    target_estimate: str,
    opened_on: str,
    due_on: str,
) -> BudgetImprovement:
    """Open tracked work on one budget component, snapshotting its rank."""
    cleaned_code = require_code("code", code)
    cleaned_component = require_text("component_name", component_name, max_length=100)
    cleaned_owner = require_text("owner", owner, max_length=100)
    target = parse_non_negative_decimal("target_estimate", target_estimate)
    opened = parse_date("opened_on", opened_on)
    due = parse_date("due_on", due_on)
    if due < opened:
        raise ValidationError(f"due_on {due} precedes opened_on {opened}")
    estimate, share, expanded, leverage = _snapshot(store, procedure_id, cleaned_component)
    if target >= estimate:
        raise ValidationError(
            f"target_estimate {target} must be below the current estimate {estimate}"
        )
    with store.mutation(actor) as actor:
        records.ensure_unique_code(store, "budget_improvements", cleaned_code, "budget improvement")
        clash = store.query_one(
            "SELECT code FROM budget_improvements WHERE procedure_id = ?"
            " AND component_name = ? AND status IN ('open', 'in_progress')",
            (procedure_id, cleaned_component),
        )
        if clash is not None:
            raise ConflictError(
                f"component {cleaned_component!r} already has open improvement {clash['code']}"
            )
        improvement_id = records.insert_fields(
            store,
            "budget_improvements",
            {
                "code": cleaned_code,
                "procedure_id": procedure_id,
                "component_name": cleaned_component,
                "owner": cleaned_owner,
                "baseline_estimate": decimal_text(estimate),
                "baseline_share_pct": decimal_text(share),
                "baseline_expanded": decimal_text(expanded),
                "leverage_pct": decimal_text(leverage),
                "target_estimate": decimal_text(target),
                "opened_on": opened.isoformat(),
                "due_on": due.isoformat(),
                "opened_by": actor,
            },
        )
        _audit(store, actor, "open", improvement_id, f"{cleaned_code}:{cleaned_component}")
    return get_improvement(store, improvement_id)


def _require_open(improvement: BudgetImprovement, verb: str) -> None:
    if not improvement.is_open:
        raise BlockedError(
            f"budget improvement {improvement.code} is {improvement.status}; cannot {verb} it"
        )


def record_progress(
    store: Store, *, actor: str, improvement_id: int, recorded_on: str, note: str | None = None
) -> ImprovementUpdate:
    """Record where the component stands now, from the live budget."""
    recorded = parse_date("recorded_on", recorded_on)
    cleaned_note = optional_text("note", note)
    with store.mutation(actor) as actor:
        improvement = get_improvement(store, improvement_id)
        _require_open(improvement, "record progress on")
        if recorded < improvement.opened_on:
            raise ValidationError(
                f"recorded_on {recorded} precedes opened_on {improvement.opened_on}"
            )
        estimate, share, expanded, _leverage = _snapshot(
            store, improvement.procedure_id, improvement.component_name
        )
        update_id = records.insert_fields(
            store,
            "budget_improvement_updates",
            {
                "improvement_id": improvement_id,
                "recorded_on": recorded.isoformat(),
                "recorded_by": actor,
                "component_estimate": decimal_text(estimate),
                "share_pct": decimal_text(share),
                "expanded": decimal_text(expanded),
                "note": cleaned_note,
            },
        )
        if improvement.status == "open":
            records.update_fields(
                store, "budget_improvements", improvement_id, {"status": "in_progress"}
            )
        _audit(store, actor, "progress", improvement_id, f"{improvement.code}:{estimate}")
    return records.get_record(
        store,
        ImprovementUpdate,
        "budget_improvement_updates",
        _UPDATE_COLUMNS,
        update_id,
        "improvement update",
    )


def _close(
    store: Store, actor: str, improvement_id: int, status: str, on: str, note: str
) -> BudgetImprovement:
    closed = parse_date("closed_on", on)
    cleaned_note = require_text("outcome_note", note)
    with store.mutation(actor) as actor:
        improvement = get_improvement(store, improvement_id)
        _require_open(improvement, f"mark {status}")
        if closed < improvement.opened_on:
            raise ValidationError(f"closed_on {closed} precedes opened_on {improvement.opened_on}")
        if status == "completed":
            estimate, _share, _expanded, _leverage = _snapshot(
                store, improvement.procedure_id, improvement.component_name
            )
            if estimate > improvement.target_estimate:
                raise BlockedError(
                    f"component {improvement.component_name!r} estimate {estimate} is still"
                    f" above target {improvement.target_estimate}; cannot complete"
                    f" {improvement.code}"
                )
        records.update_fields(
            store,
            "budget_improvements",
            improvement_id,
            {"status": status, "closed_on": closed.isoformat(), "outcome_note": cleaned_note},
        )
        _audit(store, actor, status, improvement_id, improvement.code)
    return get_improvement(store, improvement_id)


def complete_improvement(
    store: Store, *, actor: str, improvement_id: int, closed_on: str, note: str
) -> BudgetImprovement:
    """Complete only when the live estimate meets the target."""
    return _close(store, actor, improvement_id, "completed", closed_on, note)


def abandon_improvement(
    store: Store, *, actor: str, improvement_id: int, closed_on: str, note: str
) -> BudgetImprovement:
    """Abandon with a reason; the baseline snapshot stays on record."""
    return _close(store, actor, improvement_id, "abandoned", closed_on, note)


def list_improvements(
    store: Store,
    *,
    procedure_id: int | None = None,
    status: str | None = None,
    owner: str | None = None,
    limit: int | None = None,
    offset: int = 0,
) -> list[BudgetImprovement]:
    records.validate_status(
        "budget improvement", status, ("open", "in_progress", "completed", "abandoned")
    )
    return records.list_filtered(
        store,
        BudgetImprovement,
        "budget_improvements",
        _COLUMNS,
        [("procedure_id", procedure_id), ("status", status), ("owner", owner)],
        "due_on, code",
        page=(limit, offset),
    )


def list_updates(store: Store, improvement_id: int) -> list[ImprovementUpdate]:
    get_improvement(store, improvement_id)
    return records.list_records(
        store,
        ImprovementUpdate,
        f"SELECT {_UPDATE_COLUMNS} FROM budget_improvement_updates"
        " WHERE improvement_id = ? ORDER BY recorded_on, id",
        (improvement_id,),
    )
