"""Intermediate check plans: targets, validation, lifecycle, due anchor."""

from datetime import date
from decimal import Decimal

import pytest

from helpers import ACTOR, make_standard
from truemark.assets import acquire_asset
from truemark.check_plans import (
    CheckPlan,
    create_plan,
    get_plan,
    list_plans,
    next_due,
    set_plan_active,
    target_label,
)
from truemark.errors import ConflictError, NotFoundError, ValidationError
from truemark.specs import ReferenceStandard
from truemark.standards import retire_standard
from truemark.store import Store


def _asset(store: Store) -> int:
    asset = acquire_asset(
        store,
        actor=ACTOR,
        code="BAL-1",
        name="Balance",
        category="mass",
        acquired_on="2026-01-05",
        cost_cents=90000,
        useful_life_months=120,
    )
    return asset.id


def _plan(store: Store, **overrides: object) -> object:
    values: dict[str, object] = {
        "actor": ACTOR,
        "code": "CHK-GB",
        "interval_days": 30,
        "acceptance_limit": "0.01",
        "unit": "mm",
        "method": "25 mm block, three repeats",
        "starts_on": "2026-12-01",
    }
    if "standard_id" not in overrides and "asset_id" not in overrides:
        values["standard_id"] = make_standard(store).id
    values.update(overrides)
    return create_plan(store, **values)  # type: ignore[arg-type]


def test_plan_for_standard_round_trips(store: Store) -> None:
    plan = _plan(store)
    assert plan.target_kind == "standard" and plan.target_id == 1  # type: ignore[attr-defined]
    assert plan.acceptance_limit == Decimal("0.01") and plan.active  # type: ignore[attr-defined]
    assert get_plan(store, plan.id).code == "CHK-GB"  # type: ignore[attr-defined]
    assert target_label(store, plan) == "standard STD-1"  # type: ignore[arg-type]
    assert [row.code for row in list_plans(store, standard_id=1, active_only=True)] == ["CHK-GB"]


def test_plan_for_asset_and_due_anchor(store: Store) -> None:
    plan = _plan(store, code="CHK-BAL", standard_id=None, asset_id=_asset(store), unit="g")
    assert plan.target_kind == "asset"  # type: ignore[attr-defined]
    assert target_label(store, plan) == "asset BAL-1"  # type: ignore[arg-type]
    assert next_due(plan, None) == date(2026, 12, 31)  # type: ignore[arg-type]
    assert next_due(plan, date(2027, 1, 10)) == date(2027, 2, 9)  # type: ignore[arg-type]
    assert list_plans(store, asset_id=1)[0].code == "CHK-BAL"


def test_plan_target_must_be_exactly_one(store: Store) -> None:
    with pytest.raises(ValidationError, match="exactly one"):
        _plan(store, standard_id=None)
    with pytest.raises(ValidationError, match="exactly one"):
        _plan(store, standard_id=make_standard(store).id, asset_id=_asset(store))
    with pytest.raises(NotFoundError):
        _plan(store, standard_id=99)


def test_plan_rejects_retired_targets_and_bad_numbers(
    store: Store, standard: ReferenceStandard
) -> None:
    retire_standard(store, actor=ACTOR, standard_id=standard.id)
    with pytest.raises(ConflictError, match="retired"):
        _plan(store, standard_id=standard.id)
    live = make_standard(store, code="STD-2")
    with pytest.raises(ValidationError):
        _plan(store, code="CHK-X", standard_id=live.id, interval_days=0)
    with pytest.raises(ValidationError):
        _plan(store, code="CHK-Y", standard_id=live.id, acceptance_limit="0")
    with pytest.raises(ValidationError):
        _plan(store, code="CHK-Z", standard_id=live.id, method="  ")


def test_plan_retire_and_revive(store: Store) -> None:
    plan = _plan(store)
    retired = set_plan_active(store, actor=ACTOR, plan_id=plan.id, active=False)  # type: ignore[attr-defined]
    assert not retired.active and list_plans(store, active_only=True) == []
    with pytest.raises(ConflictError, match="already retired"):
        set_plan_active(store, actor=ACTOR, plan_id=plan.id, active=False)  # type: ignore[attr-defined]
    assert set_plan_active(store, actor=ACTOR, plan_id=plan.id, active=True).active  # type: ignore[attr-defined]


def test_targetless_plan_raises_typed_error(store: Store) -> None:
    orphan = CheckPlan(
        id=1,
        code="CHK-ORPHAN",
        standard_id=None,
        asset_id=None,
        interval_days=30,
        acceptance_limit=Decimal("0.01"),
        unit="mm",
        method="hand-built",
        starts_on=date(2026, 12, 1),
        active=True,
        created_by=ACTOR,
    )
    with pytest.raises(ValidationError, match="has no target"):
        _ = orphan.target_id
    with pytest.raises(ValidationError, match="no target to label"):
        target_label(store, orphan)
