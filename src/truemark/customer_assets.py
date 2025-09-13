"""Customer asset register: declared snapshots reconciled to file.

Kinds: matched, missing_in_lab (declared, no active instrument on
file), unknown_declared (on file, not declared); open until resolved.
"""

from datetime import date
from typing import NamedTuple

from truemark.customers import get_customer
from truemark.dates import parse_date
from truemark.errors import BlockedError, ConflictError, ValidationError
from truemark.instruments import list_instruments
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


DISCREPANCY_KINDS = ("missing_in_lab", "unknown_declared")
_RESOLVED = "id, snapshot_id, serial, kind, resolution, resolved_by, resolved_on"


class ReconciliationLine(NamedTuple):
    serial: str
    kind: str
    instrument_code: str | None
    declared_type: str
    resolved: bool


class DiscrepancyResolution(NamedTuple):
    id: int
    snapshot_id: int
    serial: str
    kind: str
    resolution: str
    resolved_by: str
    resolved_on: date


def list_resolutions(store: Store, snapshot_id: int) -> list[DiscrepancyResolution]:
    get_snapshot(store, snapshot_id)
    sql = f"SELECT {_RESOLVED} FROM asset_discrepancy_resolutions WHERE snapshot_id = ? ORDER BY id"
    return list_records(store, DiscrepancyResolution, sql, (snapshot_id,))


def reconcile(store: Store, snapshot_id: int) -> list[ReconciliationLine]:
    snapshot = get_snapshot(store, snapshot_id)
    declared = {asset.serial: asset for asset in list_declared(store, snapshot_id)}
    on_file = {i.serial: i for i in list_instruments(store, customer_id=snapshot.customer_id)}
    resolved = {(r.serial, r.kind) for r in list_resolutions(store, snapshot_id)}
    lines = []
    for serial in sorted(declared.keys() | on_file.keys()):
        asset, instrument = declared.get(serial), on_file.get(serial)
        if asset is not None and instrument is not None:
            kind = "matched"
        elif asset is not None:
            kind = "missing_in_lab"
        else:
            kind = "unknown_declared"
        code = instrument.code if instrument else None
        declared_type = asset.instrument_type if asset else ""
        line = ReconciliationLine(serial, kind, code, declared_type, (serial, kind) in resolved)
        lines.append(line)
    return lines


def resolve_discrepancy(
    store: Store,
    *,
    actor: str,
    snapshot_id: int,
    serial: str,
    kind: str,
    resolution: str,
    resolved_on: str,
) -> DiscrepancyResolution:
    """Close one open discrepancy; matched or unknown serials refuse."""
    kind = require_choice("kind", kind, DISCREPANCY_KINDS)
    serial = require_text("serial", serial, max_length=100)
    resolved = parse_date("resolved_on", resolved_on)
    fields = {
        "snapshot_id": snapshot_id,
        "serial": serial,
        "kind": kind,
        "resolution": require_text("resolution", resolution),
        "resolved_by": actor.strip(),
        "resolved_on": resolved.isoformat(),
    }
    with store.mutation(actor) as actor:
        snapshot = get_snapshot(store, snapshot_id)
        if resolved < snapshot.declared_on:
            raise ValidationError("resolved_on must not be before declared_on")
        open_lines = [line for line in reconcile(store, snapshot_id) if not line.resolved]
        if not any(line.serial == serial and line.kind == kind for line in open_lines):
            raise ConflictError(f"no open {kind} discrepancy for serial {serial}")
        fields["resolved_by"] = actor
        resolution_id = insert_fields(store, "asset_discrepancy_resolutions", fields)
        detail = f"{kind} {serial}"
        audit_change(store, actor, "asset_snapshot.resolve", "asset_snapshot", snapshot_id, detail)
    table = "asset_discrepancy_resolutions"
    return get_record(store, DiscrepancyResolution, table, _RESOLVED, resolution_id, "resolution")
