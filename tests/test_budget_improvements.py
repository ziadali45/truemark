"""Budget improvement tracking from sensitivity ranking."""

from decimal import Decimal

import pytest

from helpers import ACTOR, make_procedure
from test_budgets import add_repeatability, add_resolution
from truemark.budget_improvement_report import (
    dominant_open,
    improvement_progress,
    improvement_summary,
    overdue_improvements,
)
from truemark.budget_improvements import (
    BudgetImprovement,
    abandon_improvement,
    complete_improvement,
    get_improvement,
    list_improvements,
    list_updates,
    open_improvement,
    record_progress,
)
from truemark.budgets import add_component, list_components, remove_component
from truemark.errors import BlockedError, ConflictError, NotFoundError, ValidationError
from truemark.store import Store
from truemark.uncertainty import ComponentKind, Distribution


def _budgeted_procedure(store: Store) -> int:
    procedure = make_procedure(store)
    add_repeatability(store, procedure.id)
    add_resolution(store, procedure.id, estimate="0.04")
    return procedure.id


def _open(store: Store, procedure_id: int, **overrides: str) -> BudgetImprovement:
    fields = {
        "code": "IMP-REP",
        "component_name": "repeatability",
        "owner": "sam",
        "target_estimate": "0.015",
        "opened_on": "2026-12-20",
        "due_on": "2027-03-31",
    }
    fields.update(overrides)
    return open_improvement(store, actor=ACTOR, procedure_id=procedure_id, **fields)


def open_resolution_improvement(
    store: Store, procedure_id: int, due_on: str = "2027-03-31"
) -> BudgetImprovement:
    """The second seeded improvement: lee shrinking the resolution term."""
    return _open(
        store,
        procedure_id,
        code="IMP-RES",
        component_name="resolution",
        owner="lee",
        target_estimate="0.02",
        due_on=due_on,
    )


def _progress(store: Store, improvement_id: int, on: str, note: str | None = None):
    return record_progress(
        store, actor="sam", improvement_id=improvement_id, recorded_on=on, note=note
    )


def _complete(store: Store, improvement_id: int, on: str, note: str) -> BudgetImprovement:
    return complete_improvement(
        store, actor="sam", improvement_id=improvement_id, closed_on=on, note=note
    )


def _abandon(store: Store, improvement_id: int, on: str, note: str) -> BudgetImprovement:
    return abandon_improvement(
        store, actor=ACTOR, improvement_id=improvement_id, closed_on=on, note=note
    )


def _replace_repeatability(store: Store, procedure_id: int, estimate: str) -> None:
    """Swap the component for one measured by the improved method."""
    stored = next(
        item for item in list_components(store, procedure_id) if item.name == "repeatability"
    )
    remove_component(store, actor=ACTOR, component_id=stored.id)
    add_component(
        store,
        actor=ACTOR,
        procedure_id=procedure_id,
        name="repeatability",
        kind=ComponentKind.TYPE_A,
        distribution=Distribution.NORMAL,
        estimate=estimate,
        degrees_of_freedom=19,
        source="20 repeated readings after fixture change",
    )


def test_open_snapshots_sensitivity_figures(store: Store) -> None:
    procedure_id = _budgeted_procedure(store)
    improvement = _open(store, procedure_id)
    assert improvement.status == "open" and improvement.is_open
    assert improvement.baseline_estimate == Decimal("0.03")
    # 0.03^2 of (0.03^2 + (0.04/sqrt(3))^2) is about 62.8% of variance.
    assert Decimal("62") < improvement.baseline_share_pct < Decimal("64")
    assert improvement.baseline_expanded > 0
    assert improvement.leverage_pct > 10
    assert improvement.target_estimate == Decimal("0.015")
    assert get_improvement(store, improvement.id).code == "IMP-REP"
    audit = store.list_audit(entity_type="budget_improvement", entity_id=improvement.id)
    assert audit[0].action == "budget_improvement.open"


def test_open_refusals(store: Store) -> None:
    procedure_id = _budgeted_procedure(store)
    _open(store, procedure_id)
    with pytest.raises(ConflictError, match="already has open improvement"):
        _open(store, procedure_id, code="IMP-DUP")
    with pytest.raises(ConflictError, match="already exists"):
        _open(store, procedure_id, component_name="resolution")
    with pytest.raises(ValidationError, match="no uncertainty component"):
        _open(store, procedure_id, code="IMP-X", component_name="temperature")
    with pytest.raises(ValidationError, match="below the current estimate"):
        _open(
            store, procedure_id, code="IMP-Y", component_name="resolution", target_estimate="0.04"
        )
    with pytest.raises(ValidationError, match="precedes opened_on"):
        _open(store, procedure_id, code="IMP-Z", component_name="resolution", due_on="2026-01-01")
    with pytest.raises(NotFoundError, match="budget improvement not found"):
        get_improvement(store, 999)


def test_progress_and_completion_follow_live_budget(store: Store) -> None:
    procedure_id = _budgeted_procedure(store)
    improvement = _open(store, procedure_id)
    first = _progress(store, improvement.id, "2027-01-15", "fixture ordered")
    assert first.component_estimate == Decimal("0.03")
    assert get_improvement(store, improvement.id).status == "in_progress"
    with pytest.raises(BlockedError, match="still above target"):
        _complete(store, improvement.id, "2027-01-20", "done")
    _replace_repeatability(store, procedure_id, "0.02")
    second = _progress(store, improvement.id, "2027-02-01")
    assert second.component_estimate == Decimal("0.02")
    assert second.expanded < first.expanded
    progress = improvement_progress(store, improvement.id)
    assert progress.updates == 2
    assert progress.achieved_pct == Decimal("66.66666666666666666666666667") or (
        Decimal("66") < progress.achieved_pct < Decimal("67")
    )
    _replace_repeatability(store, procedure_id, "0.014")
    done = _complete(store, improvement.id, "2027-02-20", "fixture change verified")
    assert done.status == "completed" and not done.is_open
    assert done.closed_on is not None and done.closed_on.isoformat() == "2027-02-20"
    with pytest.raises(BlockedError, match="cannot record progress"):
        _progress(store, improvement.id, "2027-03-01")
    assert [item.recorded_by for item in list_updates(store, improvement.id)] == ["sam", "sam"]


def test_abandon_and_listing_filters(store: Store) -> None:
    procedure_id = _budgeted_procedure(store)
    improvement = _open(store, procedure_id)
    other = open_resolution_improvement(store, procedure_id)
    abandoned = _abandon(store, other.id, "2027-01-10", "resolution is instrument-limited")
    assert abandoned.status == "abandoned"
    assert [item.code for item in list_improvements(store, status="open")] == ["IMP-REP"]
    assert [item.code for item in list_improvements(store, owner="lee")] == ["IMP-RES"]
    assert len(list_improvements(store, procedure_id=procedure_id)) == 2
    with pytest.raises(ValidationError, match="unknown budget improvement status"):
        list_improvements(store, status="pending")
    assert improvement.id != other.id


def test_summary_overdue_and_dominant(store: Store) -> None:
    procedure_id = _budgeted_procedure(store)
    _open(store, procedure_id)
    open_resolution_improvement(store, procedure_id, due_on="2027-06-30")
    summary = improvement_summary(store, as_of="2027-04-15")
    assert (summary.open_count, summary.in_progress_count) == (2, 0)
    assert summary.overdue_count == 1 and summary.owners == 2
    overdue = overdue_improvements(store, as_of="2027-04-15")
    assert [(row.code, row.days_overdue) for row in overdue] == [("IMP-REP", 15)]
    assert overdue_improvements(store, as_of="2027-03-31") == []
    ranked = dominant_open(store)
    assert [item.code for item in ranked] == ["IMP-REP", "IMP-RES"]
    assert [item.code for item in dominant_open(store, limit=1)] == ["IMP-REP"]
    with pytest.raises(ValidationError, match="limit"):
        dominant_open(store, limit=0)


def test_progress_before_opening_refused(store: Store) -> None:
    procedure_id = _budgeted_procedure(store)
    improvement = _open(store, procedure_id)
    with pytest.raises(ValidationError, match="precedes opened_on"):
        _progress(store, improvement.id, "2026-12-01")
    with pytest.raises(ValidationError, match="precedes opened_on"):
        _abandon(store, improvement.id, "2026-12-01", "too early")
    progress = improvement_progress(store, improvement.id)
    assert progress.updates == 0 and progress.achieved_pct == 0
    assert progress.latest_estimate == progress.baseline_estimate
