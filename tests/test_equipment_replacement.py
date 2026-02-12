"""Equipment replacement: scoring, schedule, budget, plans."""

from datetime import date
from decimal import Decimal

import pytest

from helpers import ACTOR
from truemark.assets import acquire_asset
from truemark.assets_lifecycle import dispose_asset, transition_asset
from truemark.equipment_replacement import (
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


def _old_asset(store: Store) -> int:
    asset = acquire_asset(
        store,
        actor=ACTOR,
        code="OLD-1",
        name="Old balance",
        category="balance",
        acquired_on="2020-01-15",
        cost_cents=100000,
        useful_life_months=60,
    )
    transition_asset(
        store,
        actor=ACTOR,
        asset_id=asset.id,
        target="maintenance",
        on="2025-06-01",
        cost_cents=20000,
    )
    transition_asset(store, actor=ACTOR, asset_id=asset.id, target="in_service", on="2025-06-20")
    transition_asset(
        store,
        actor=ACTOR,
        asset_id=asset.id,
        target="maintenance",
        on="2025-11-01",
        cost_cents=30000,
    )
    return asset.id


def _young_asset(store: Store) -> int:
    asset = acquire_asset(
        store,
        actor=ACTOR,
        code="NEW-1",
        name="New caliper",
        category="caliper",
        acquired_on="2025-06-01",
        cost_cents=50000,
        useful_life_months=120,
    )
    return asset.id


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
        create_plan(
            store,
            actor=ACTOR,
            code="RP-2",
            asset_id=asset_id,
            planned_on="2026-04-01",
            budget_cents=1,
            created_on=AS_OF,
        )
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
        create_plan(
            store,
            actor=ACTOR,
            code="RP-9",
            asset_id=asset_id,
            planned_on="2026-03-01",
            budget_cents=1,
            created_on=AS_OF,
        )
    assert replacement_scores(store, as_of=AS_OF) == []
