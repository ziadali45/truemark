"""Equipment asset lifecycle and depreciation."""

from datetime import date

import pytest

from helpers import ACTOR
from truemark.assets import acquire_asset
from truemark.assets_lifecycle import dispose_asset, list_assets, transition_asset
from truemark.assets_register import asset_register, list_asset_events
from truemark.errors import ConflictError, InvalidTransitionError, ValidationError
from truemark.store import Store


def make_asset(store: Store, code: str = "AST-1") -> int:
    asset = acquire_asset(
        store,
        actor=ACTOR,
        code=code,
        name="Coordinate measuring machine",
        category="dimensional",
        acquired_on="2026-01-15",
        cost_cents=1200000,
        useful_life_months=60,
        salvage_cents=120000,
        serial="CMM-9",
    )
    return asset.id


def test_book_value_straight_line(store: Store) -> None:
    asset_id = make_asset(store)
    asset = list_assets(store)[0]
    assert asset.id == asset_id
    assert asset.book_value_cents(date(2026, 1, 15)) == 1200000
    # 12 months of 60: depreciate 12/60 of 1,080,000 = 216,000.
    assert asset.book_value_cents(date(2027, 1, 15)) == 984000
    assert asset.book_value_cents(date(2032, 1, 15)) == 120000


def test_lifecycle_and_disposal(store: Store) -> None:
    asset_id = make_asset(store)
    transition_asset(
        store,
        actor=ACTOR,
        asset_id=asset_id,
        target="maintenance",
        on="2026-06-01",
        cost_cents=50000,
    )
    with pytest.raises(ConflictError, match="in maintenance"):
        dispose_asset(
            store, actor=ACTOR, asset_id=asset_id, method="sold", disposed_on="2026-06-02"
        )
    transition_asset(store, actor=ACTOR, asset_id=asset_id, target="in_service", on="2026-06-10")
    transition_asset(store, actor=ACTOR, asset_id=asset_id, target="retired", on="2027-01-01")
    disposed = dispose_asset(
        store,
        actor=ACTOR,
        asset_id=asset_id,
        method="sold",
        disposed_on="2027-02-01",
        proceeds_cents=300000,
    )
    assert disposed.status == "disposed"
    assert disposed.disposal_proceeds_cents == 300000
    kinds = [event.kind for event in list_asset_events(store, asset_id)]
    assert kinds == ["acquired", "maintenance_start", "maintenance_end", "retired", "disposed"]
    register = asset_register(store, as_of=date(2027, 2, 1))
    assert register.disposed == 1
    assert register.book_value_cents == 0
    assert register.maintenance_cost_cents == 50000
    assert register.disposal_proceeds_cents == 300000


def test_asset_validation(store: Store) -> None:
    with pytest.raises(ValidationError, match="salvage must not exceed"):
        acquire_asset(
            store,
            actor=ACTOR,
            code="AST-X",
            name="Gauge",
            category="dimensional",
            acquired_on="2026-01-01",
            cost_cents=100,
            useful_life_months=12,
            salvage_cents=200,
        )
    asset_id = make_asset(store)
    with pytest.raises(InvalidTransitionError, match="not maintenance"):
        transition_asset(
            store, actor=ACTOR, asset_id=asset_id, target="in_service", on="2026-02-01"
        )
    with pytest.raises(ValidationError, match="method must be one of"):
        dispose_asset(
            store, actor=ACTOR, asset_id=asset_id, method="lost", disposed_on="2026-02-01"
        )
