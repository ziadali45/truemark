"""Depreciation policies, schedules, book values and write-offs."""

from datetime import date

import pytest

from helpers import ACTOR
from truemark.assets import EquipmentAsset, acquire_asset
from truemark.assets_depreciation import (
    asset_schedule,
    book_value_on,
    depreciation_schedule,
    get_policy,
    set_policy,
)
from truemark.assets_depreciation_report import (
    annual_charge_summary,
    book_value_report,
    get_write_off,
)
from truemark.assets_lifecycle import dispose_asset
from truemark.assets_register import asset_register
from truemark.errors import ConflictError, ValidationError
from truemark.store import Store


def _asset(store: Store, code: str = "AST-1") -> EquipmentAsset:
    return acquire_asset(
        store,
        actor=ACTOR,
        code=code,
        name="Reference balance",
        category="mass",
        acquired_on="2026-01-15",
        cost_cents=120000,
        useful_life_months=10,
        salvage_cents=20000,
    )


def test_straight_line_schedule_lands_on_salvage(store: Store) -> None:
    asset = _asset(store)
    schedule = asset_schedule(store, asset.id)  # no policy: straight-line
    assert len(schedule) == 10
    assert [p.charge_cents for p in schedule] == [10000] * 10
    assert schedule[0].period_end == date(2026, 2, 15)
    assert schedule[0].closing_cents == 110000
    assert schedule[-1].accumulated_cents == 100000
    assert schedule[-1].closing_cents == asset.salvage_cents
    for period in schedule:
        as_of = period.period_end
        assert period.closing_cents == asset.book_value_cents(as_of)


def test_declining_balance_schedule_and_book_value(store: Store) -> None:
    asset = _asset(store)
    policy = set_policy(
        store,
        actor=ACTOR,
        asset_id=asset.id,
        method="declining_balance",
        annual_rate_bps=6000,
        set_on="2026-01-15",
    )
    assert policy.annual_rate_bps == 6000 and policy.set_by == ACTOR
    schedule = asset_schedule(store, asset.id)
    assert schedule[0].charge_cents == 5000  # 5% of (120000 - 20000)
    assert schedule[1].charge_cents == 4750  # 5% of (115000 - 20000)
    assert schedule[-1].closing_cents == 20000
    assert all(p.closing_cents >= 20000 for p in schedule)
    assert book_value_on(store, asset, date(2026, 1, 15)) == 120000
    assert book_value_on(store, asset, date(2026, 3, 15)) == 110250
    assert book_value_on(store, asset, date(2027, 6, 15)) == 20000


def test_policy_replace_and_refusals(store: Store) -> None:
    asset = _asset(store)
    assert get_policy(store, asset.id) is None
    with pytest.raises(ValidationError, match=r"annual_rate_bps in 1\.\.10000"):
        set_policy(
            store, actor=ACTOR, asset_id=asset.id, method="declining_balance", set_on="2026-01-15"
        )
    with pytest.raises(ValidationError, match="takes no annual_rate_bps"):
        set_policy(
            store,
            actor=ACTOR,
            asset_id=asset.id,
            method="straight_line",
            annual_rate_bps=500,
            set_on="2026-01-15",
        )
    with pytest.raises(ValidationError, match="method"):
        set_policy(store, actor=ACTOR, asset_id=asset.id, method="units", set_on="2026-01-15")
    with pytest.raises(ValidationError, match="before acquired_on"):
        set_policy(
            store, actor=ACTOR, asset_id=asset.id, method="straight_line", set_on="2026-01-01"
        )
    set_policy(
        store,
        actor=ACTOR,
        asset_id=asset.id,
        method="declining_balance",
        annual_rate_bps=6000,
        set_on="2026-01-15",
    )
    replaced = set_policy(
        store, actor=ACTOR, asset_id=asset.id, method="straight_line", set_on="2026-02-01"
    )
    assert replaced.method == "straight_line" and replaced.annual_rate_bps == 0
    audit = store.list_audit(entity_type="asset", entity_id=asset.id)
    assert "asset.depreciation_policy" in [entry.action for entry in audit]


def test_schedule_rejects_unknown_method(store: Store) -> None:
    asset = _asset(store)
    with pytest.raises(ValidationError, match="method"):
        depreciation_schedule(asset, "double_declining", 4000)


def test_disposal_write_off_gain_and_policy_freeze(store: Store) -> None:
    asset = _asset(store)
    set_policy(
        store,
        actor=ACTOR,
        asset_id=asset.id,
        method="declining_balance",
        annual_rate_bps=6000,
        set_on="2026-01-15",
    )
    assert get_write_off(store, asset.id) is None
    dispose_asset(
        store,
        actor=ACTOR,
        asset_id=asset.id,
        method="sold",
        disposed_on="2026-03-15",
        proceeds_cents=115000,
    )
    write_off = get_write_off(store, asset.id)
    assert write_off is not None
    assert write_off.method == "declining_balance"
    assert write_off.book_value_cents == 110250
    assert write_off.gain_loss_cents == 4750
    assert write_off.recorded_by == ACTOR
    with pytest.raises(ConflictError, match="policy is frozen"):
        set_policy(
            store, actor=ACTOR, asset_id=asset.id, method="straight_line", set_on="2026-03-16"
        )


def test_disposal_write_off_loss_straight_line_default(store: Store) -> None:
    asset = _asset(store)
    dispose_asset(
        store,
        actor=ACTOR,
        asset_id=asset.id,
        method="scrapped",
        disposed_on="2026-03-15",
        proceeds_cents=5000,
    )
    write_off = get_write_off(store, asset.id)
    assert write_off is not None
    assert write_off.method == "straight_line"
    assert write_off.book_value_cents == 100000  # two months at 10000
    assert write_off.gain_loss_cents == -95000


def test_annual_charge_summary_by_calendar_year(store: Store) -> None:
    declining = _asset(store, "AST-D")
    _asset(store, "AST-S")
    set_policy(
        store,
        actor=ACTOR,
        asset_id=declining.id,
        method="declining_balance",
        annual_rate_bps=6000,
        set_on="2026-01-15",
    )
    summary = annual_charge_summary(store, year=2026)
    # Period-ends Feb..Nov 2026: all ten periods fall in 2026.
    assert [(row.asset_code, row.charge_cents, row.closing_cents) for row in summary] == [
        ("AST-D", 100000, 20000),
        ("AST-S", 100000, 20000),
    ]
    assert summary[0].method == "declining_balance"
    assert summary[1].accumulated_cents == 100000
    assert annual_charge_summary(store, year=2027) == []
    with pytest.raises(ValidationError, match="calendar year"):
        annual_charge_summary(store, year=99)


def test_book_value_report_and_register_use_policy(store: Store) -> None:
    declining = _asset(store, "AST-D")
    _asset(store, "AST-S")
    set_policy(
        store,
        actor=ACTOR,
        asset_id=declining.id,
        method="declining_balance",
        annual_rate_bps=6000,
        set_on="2026-01-15",
    )
    rows = book_value_report(store, as_of=date(2026, 3, 15))
    assert [(r.asset_code, r.method, r.book_value_cents) for r in rows] == [
        ("AST-D", "declining_balance", 110250),
        ("AST-S", "straight_line", 100000),
    ]
    assert rows[0].accumulated_cents == 9750
    register = asset_register(store, as_of=date(2026, 3, 15))
    assert register.book_value_cents == 210250
    dispose_asset(
        store,
        actor=ACTOR,
        asset_id=declining.id,
        method="sold",
        disposed_on="2026-03-15",
        proceeds_cents=110250,
    )
    assert [r.asset_code for r in book_value_report(store, as_of=date(2026, 3, 15))] == ["AST-S"]
    included = book_value_report(store, as_of=date(2026, 3, 15), include_disposed=True)
    assert [r.asset_code for r in included] == ["AST-D", "AST-S"]
