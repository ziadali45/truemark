"""Customer asset register: declared snapshots; see customer_assets_reconcile."""

from datetime import date
from typing import NamedTuple

from truemark.customers import get_customer
from truemark.dates import parse_date
from truemark.errors import BlockedError, ConflictError
from truemark.records import (
    audit_change,
    create_coded,
    get_record,
    insert_fields,
    list_filtered,
    list_records,
)
from truemark.store import Store
from truemark.validation import optional_text, require_choice, require_code, require_text

_COLUMNS = "id, code, customer_id, declared_on, source, recorded_by, note"
_DECLARED = "id, snapshot_id, serial, instrument_type, description"


class AssetSnapshot(NamedTuple):
    id: int
    code: str
    customer_id: int
    declared_on: date
    source: str
    recorded_by: str
    note: str


class DeclaredAsset(NamedTuple):
    id: int
    snapshot_id: int
    serial: str
    instrument_type: str
    description: str


def create_snapshot(
    store: Store,
    *,
    actor: str,
    code: str,
    customer_id: int,
    declared_on: str,
    source: str = "recorded",
    note: str = "",
) -> AssetSnapshot:
    code = require_code("code", code)
    fields = {
        "customer_id": customer_id,
        "declared_on": parse_date("declared_on", declared_on).isoformat(),
        "source": require_choice("source", source, ("recorded", "imported")),
        "recorded_by": actor.strip(),
        "note": optional_text("note", note),
    }
    with store.mutation(actor) as actor:
        customer = get_customer(store, customer_id)
        if not customer.active:
            raise BlockedError(f"customer {customer.code} is inactive")
        table, label = "customer_asset_snapshots", "asset snapshot"
        snapshot_id = create_coded(store, actor, table, label, "asset_snapshot", code, fields)
    return get_snapshot(store, snapshot_id)


def get_snapshot(store: Store, snapshot_id: int) -> AssetSnapshot:
    table = "customer_asset_snapshots"
    return get_record(store, AssetSnapshot, table, _COLUMNS, snapshot_id, "snapshot")


def list_snapshots(store: Store, customer_id: int) -> list[AssetSnapshot]:
    get_customer(store, customer_id)
    table = "customer_asset_snapshots"
    filters = [("customer_id", customer_id)]
    return list_filtered(store, AssetSnapshot, table, _COLUMNS, filters, "declared_on, id")


def add_declared_asset(
    store: Store,
    *,
    actor: str,
    snapshot_id: int,
    serial: str,
    instrument_type: str = "",
    description: str = "",
) -> DeclaredAsset:
    serial = require_text("serial", serial, max_length=100)
    kind = optional_text("instrument_type", instrument_type, max_length=64)
    detail = optional_text("description", description)
    fields = {
        "snapshot_id": snapshot_id,
        "serial": serial,
        "instrument_type": kind,
        "description": detail,
    }
    with store.mutation(actor) as actor:
        snapshot = get_snapshot(store, snapshot_id)
        clash = store.query_one(
            "SELECT id FROM customer_declared_assets WHERE snapshot_id = ? AND serial = ?",
            (snapshot_id, serial),
        )
        if clash is not None:
            raise ConflictError(f"serial {serial} already declared in snapshot {snapshot.code}")
        asset_id = insert_fields(store, "customer_declared_assets", fields)
        audit_change(store, actor, "asset_snapshot.declare", "asset_snapshot", snapshot_id, serial)
    return DeclaredAsset(asset_id, snapshot_id, serial, kind, detail)


def list_declared(store: Store, snapshot_id: int) -> list[DeclaredAsset]:
    get_snapshot(store, snapshot_id)
    sql = f"SELECT {_DECLARED} FROM customer_declared_assets WHERE snapshot_id = ? ORDER BY serial"
    return list_records(store, DeclaredAsset, sql, (snapshot_id,))
