"""Asset lifecycle events and register totals."""

from datetime import date
from typing import NamedTuple

from truemark import records
from truemark.assets import get_asset
from truemark.assets_depreciation import book_value_on
from truemark.assets_lifecycle import list_assets
from truemark.store import Store


class AssetEvent(NamedTuple):
    id: int
    asset_id: int
    kind: str
    occurred_on: date
    recorded_by: str
    note: str
    cost_cents: int


def list_asset_events(store: Store, asset_id: int) -> list[AssetEvent]:
    get_asset(store, asset_id)
    return records.list_records(
        store,
        AssetEvent,
        "SELECT id, asset_id, kind, occurred_on, recorded_by, note, cost_cents"
        " FROM asset_events WHERE asset_id = ? ORDER BY occurred_on, id",
        (asset_id,),
    )


class AssetRegister(NamedTuple):
    assets: int
    in_service: int
    maintenance: int
    retired: int
    disposed: int
    total_cost_cents: int
    book_value_cents: int
    maintenance_cost_cents: int
    disposal_proceeds_cents: int


def asset_register(store: Store, *, as_of: date) -> AssetRegister:
    assets = list_assets(store)
    row = store.query_one(
        "SELECT COALESCE(SUM(cost_cents), 0) FROM asset_events"
        " WHERE kind IN ('maintenance_start', 'maintenance_end')"
    )
    counts = {status: 0 for status in ("in_service", "maintenance", "retired", "disposed")}
    for asset in assets:
        counts[asset.status] += 1
    return AssetRegister(
        assets=len(assets),
        in_service=counts["in_service"],
        maintenance=counts["maintenance"],
        retired=counts["retired"],
        disposed=counts["disposed"],
        total_cost_cents=sum(asset.cost_cents for asset in assets),
        book_value_cents=sum(
            book_value_on(store, asset, as_of)
            for asset in assets if asset.status != "disposed"
        ),
        maintenance_cost_cents=int(row[0]) if row else 0,
        disposal_proceeds_cents=sum(asset.disposal_proceeds_cents for asset in assets),
    )
