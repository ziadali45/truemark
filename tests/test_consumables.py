"""Consumables inventory, stock reports and customer asset register."""

import pytest

from helpers import ACTOR, make_instrument, make_job
from truemark import consumables as items
from truemark import consumables_report as report
from truemark import consumables_stock as stock
from truemark import customer_assets as assets
from truemark.customers import set_customer_active
from truemark.errors import BlockedError, ConflictError, ValidationError
from truemark.specs import Customer
from truemark.store import Store


def _item(store: Store, code: str = "WIPE", reorder: int = 5) -> items.ConsumableItem:
    fields = {"actor": ACTOR, "code": code, "name": "Wipes", "unit": "pack"}
    return items.create_item(store, reorder_level=reorder, **fields)


def _move(store: Store, item_id: int, kind: str, quantity: int, **extra: object) -> object:
    fields: dict[str, object] = {"actor": ACTOR, "item_id": item_id, "kind": kind}
    fields.update(quantity=quantity, occurred_on="2026-12-20", **extra)
    return stock.record_movement(store, **fields)  # type: ignore[arg-type]


def _resolve(store: Store, snap_id: int, serial: str, kind: str, on: str = "2026-12-21") -> object:
    fields = {"actor": ACTOR, "snapshot_id": snap_id, "serial": serial, "kind": kind}
    return assets.resolve_discrepancy(store, resolution="checked", resolved_on=on, **fields)


def test_movements_balance_and_never_negative(store: Store) -> None:
    item, job = _item(store), make_job(store)
    _move(store, item.id, "receive", 20, unit_cost_cents=150, expires_on="2027-01-10")
    _move(store, item.id, "receive", 10, unit_cost_cents=200, expires_on="2026-12-31")
    _move(store, item.id, "issue", 8, job_id=job.id)
    _move(store, item.id, "adjust", -2, reason="count correction")
    _move(store, item.id, "expire", 3, reason="past expiry")
    assert stock.stock_balance(store, item.id) == 17
    kinds = [m.kind for m in stock.list_movements(store, item.id)]
    assert kinds == ["receive", "receive", "issue", "adjust", "expire"]
    with pytest.raises(BlockedError, match="exceeds stock"):
        _move(store, item.id, "issue", 18)
    with pytest.raises(ValidationError, match="reason"):
        _move(store, item.id, "adjust", 1)
    with pytest.raises(ValidationError, match="receive movements only"):
        _move(store, item.id, "issue", 1, unit_cost_cents=10)
    with pytest.raises(ValidationError, match="expires_on"):
        _move(store, item.id, "issue", 1, expires_on="2027-01-01")
    with pytest.raises(ValidationError, match="kind"):
        _move(store, item.id, "lose", 1)
    items.set_item_active(store, actor=ACTOR, item_id=item.id, active=False)
    with pytest.raises(BlockedError, match="inactive"):
        _move(store, item.id, "receive", 1)
    assert items.get_item_by_code(store, "WIPE").id == item.id
    assert items.list_items(store, active_only=True) == []


def test_stock_report_low_expiry_and_valuation(store: Store) -> None:
    item, other = _item(store), _item(store, code="GLOVE", reorder=2)
    _move(store, item.id, "receive", 20, unit_cost_cents=150, expires_on="2027-01-10")
    _move(store, item.id, "receive", 10, unit_cost_cents=200, expires_on="2026-12-31")
    _move(store, item.id, "issue", 25)
    _move(store, other.id, "receive", 2)
    lines = {line.code: line for line in report.stock_report(store)}
    assert lines["WIPE"].balance == 5 and lines["WIPE"].low
    assert lines["WIPE"].last_unit_cost_cents == 200 and lines["WIPE"].value_cents == 1000
    assert [line.code for line in report.low_stock(store)] == ["GLOVE", "WIPE"]
    summary = report.stock_summary(store)
    assert (summary.items, summary.low_items, summary.total_value_cents) == (2, 2, 1000)
    assert summary.uncosted_items == 1
    lots = report.expiring_lots(store, as_of="2026-12-20", within_days=30)
    assert [(lot.code, lot.quantity_remaining, lot.days_left) for lot in lots] == [("WIPE", 5, 21)]


def test_customer_asset_reconciliation_and_resolution(store: Store, customer: Customer) -> None:
    make_instrument(store, customer.id, code="CAL-1")
    make_instrument(store, customer.id, code="CAL-2")
    fields = {"actor": ACTOR, "code": "SNAP-1", "customer_id": customer.id}
    snap = assets.create_snapshot(store, declared_on="2026-12-20", source="imported", **fields)
    for serial in ("SN-CAL-1", "SN-UNKNOWN"):
        declare = {"actor": ACTOR, "snapshot_id": snap.id, "serial": serial}
        assets.add_declared_asset(store, instrument_type="caliper", **declare)
    with pytest.raises(ConflictError, match="already declared"):
        assets.add_declared_asset(store, actor=ACTOR, snapshot_id=snap.id, serial="SN-CAL-1")
    lines = {line.serial: line for line in assets.reconcile(store, snap.id)}
    assert lines["SN-CAL-1"].kind == "matched" and lines["SN-CAL-1"].instrument_code == "CAL-1"
    assert lines["SN-UNKNOWN"].kind == "missing_in_lab"
    assert lines["SN-CAL-2"].kind == "unknown_declared" and not lines["SN-CAL-2"].resolved
    assert _resolve(store, snap.id, "SN-UNKNOWN", "missing_in_lab").resolution == "checked"  # type: ignore[attr-defined]
    assert assets.list_resolutions(store, snap.id)[0].serial == "SN-UNKNOWN"
    after = {line.serial: line for line in assets.reconcile(store, snap.id)}
    assert after["SN-UNKNOWN"].resolved
    with pytest.raises(ConflictError, match="no open"):
        _resolve(store, snap.id, "SN-CAL-1", "missing_in_lab")
    with pytest.raises(ValidationError, match="before declared_on"):
        _resolve(store, snap.id, "SN-CAL-2", "unknown_declared", on="2026-12-19")
    assert [s.code for s in assets.list_snapshots(store, customer.id)] == ["SNAP-1"]
    assert [a.serial for a in assets.list_declared(store, snap.id)] == ["SN-CAL-1", "SN-UNKNOWN"]
    set_customer_active(store, actor=ACTOR, customer_id=customer.id, active=False)
    with pytest.raises(BlockedError, match="inactive"):
        fields["code"] = "SNAP-2"
        assets.create_snapshot(store, declared_on="2026-12-22", **fields)
