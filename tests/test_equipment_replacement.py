"""Equipment replacement: scoring, schedule, budget, plans."""

from datetime import date
from decimal import Decimal

import pytest

from helpers import ACTOR
from truemark.assets import acquire_asset
from truemark.assets_lifecycle import dispose_asset, transition_asset
from truemark.equipment_replacement import (
    ReplacementPlan,
    budget_by_category,
    budget_rollup,
    create_plan,
    list_plans,
    replacement_schedule,
    replacement_scores,
    transition_plan,
)
from truemark.errors import ConflictError, ValidationError
from truemark.store import Store

AS_OF = "2026-01-15"


def _acquire(
    store: Store, code: str, name: str, category: str, on: str, cost: int, life: int
) -> int:
    asset = acquire_asset(
        store,
        actor=ACTOR,
        code=code,
        name=name,
        category=category,
        acquired_on=on,
        cost_cents=cost,
        useful_life_months=life,
    )
    return asset.id


def _plan(store: Store, code: str, asset_id: int, planned_on: str, budget: int) -> ReplacementPlan:
    return create_plan(
        store,
        actor=ACTOR,
        code=code,
        asset_id=asset_id,
        planned_on=planned_on,
        budget_cents=budget,
        created_on=AS_OF,
    )


def _maintain(store: Store, asset_id: int, on: str, cost_cents: int) -> None:
    transition_asset(
        store,
        actor=ACTOR,
        asset_id=asset_id,
        target="maintenance",
        on=on,
        cost_cents=cost_cents,
    )


def _old_asset(store: Store) -> int:
    asset_id = _acquire(store, "OLD-1", "Old balance", "balance", "2020-01-15", 100000, 60)
    _maintain(store, asset_id, "2025-06-01", 20000)
    transition_asset(store, actor=ACTOR, asset_id=asset_id, target="in_service", on="2025-06-20")
    _maintain(store, asset_id, "2025-11-01", 30000)
    return asset_id


def _young_asset(store: Store) -> int:
    return _acquire(store, "NEW-1", "New caliper", "caliper", "2025-06-01", 50000, 120)


def test_replacement_scores_exact(store: Store) -> None:
    _old_asset(store)
    _young_asset(store)
    scores = replacement_scores(store, as_of=AS_OF)
    assert [row.asset_code for row in scores] == ["OLD-1", "NEW-1"]
    old, young = scores
    assert old.age_months == 72
    assert old.age_ratio_pct == Decimal("120.0")
    assert old.maintenance_events_12m == 2
    assert old.maintenance_cost_12m_cents == 50000
    assert old.score == 73
    assert old.tier == "replace_now"
    assert (young.score, young.tier) == (2, "healthy")


def test_schedule_and_budget_rollup(store: Store) -> None:
    _old_asset(store)
    _young_asset(store)
    schedule = replacement_schedule(store, as_of=AS_OF, horizon_months=36)
    assert len(schedule) == 1
    due = schedule[0]
    assert due.asset_code == "OLD-1"
    assert due.replace_on == date(2026, 1, 15)  # failing: pulled to today
    assert due.estimated_cost_cents == 100000
    years = budget_rollup(store, as_of=AS_OF, horizon_months=36)
    assert [(row.year, row.assets_due, row.cumulative_cents) for row in years] == [
        (2026, 1, 100000)
    ]
    categories = budget_by_category(store, as_of=AS_OF, horizon_months=36)
    assert [(row.category, row.estimated_cents) for row in categories] == [("balance", 100000)]
    with pytest.raises(ValidationError, match="horizon_months"):
        replacement_schedule(store, as_of=AS_OF, horizon_months=0)


def test_plan_lifecycle_and_guards(store: Store) -> None:
    asset_id = _old_asset(store)
    plan = create_plan(
        store,
        actor=ACTOR,
        code="RP-1",
        asset_id=asset_id,
        planned_on="2026-03-01",
        budget_cents=110000,
        created_on=AS_OF,
        note="quoted",
    )
    assert plan.score_at_plan == 73
    assert plan.status == "planned"
    with pytest.raises(ConflictError, match="already has open replacement plan"):
        _plan(store, "RP-2", asset_id, "2026-04-01", 1)
    with pytest.raises(ConflictError, match="cannot move to completed"):
        transition_plan(store, actor=ACTOR, plan_id=plan.id, target="completed", on=AS_OF)
    approved = transition_plan(
        store, actor=ACTOR, plan_id=plan.id, target="approved", on="2026-01-20"
    )
    assert approved.decided_by == ACTOR
    assert approved.decided_on == date(2026, 1, 20)
    completed = transition_plan(
        store, actor=ACTOR, plan_id=plan.id, target="completed", on="2026-03-02"
    )
    assert completed.status == "completed"
    assert [row.code for row in list_plans(store, status="completed")] == ["RP-1"]
    audit = store.list_audit(entity_type="replacement_plan", entity_id=plan.id)
    assert [entry.action for entry in audit] == [
        "replacement_plan.completed",
        "replacement_plan.approved",
        "replacement_plan.create",
    ]


def test_plan_refused_for_disposed_asset(store: Store) -> None:
    asset_id = _young_asset(store)
    dispose_asset(
        store, actor=ACTOR, asset_id=asset_id, method="scrapped", disposed_on="2026-01-10"
    )
    with pytest.raises(ConflictError, match="disposed"):
        _plan(store, "RP-9", asset_id, "2026-03-01", 1)
    assert replacement_scores(store, as_of=AS_OF) == []
