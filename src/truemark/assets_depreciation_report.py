"""Book-value reporting and disposal write-offs.

Disposal freezes the numbers: the write-off row records the book
value under the asset's depreciation policy on the disposal date
and the resulting gain or loss against proceeds, in the same
transaction as the lifecycle transition, so the register can never
show a disposed asset without its write-off.
"""

from datetime import date
from typing import NamedTuple

from truemark import records
from truemark.assets import ASSET_COLUMNS, EquipmentAsset, get_asset
from truemark.assets_depreciation import book_value_on, get_policy
from truemark.errors import ConflictError
from truemark.store import Store


class BookValueRow(NamedTuple):
    asset_code: str
    category: str
    status: str
    method: str
    cost_cents: int
    accumulated_cents: int
    book_value_cents: int
    salvage_cents: int


def book_value_report(store: Store, *, as_of: date,
                      include_disposed: bool = False) -> list[BookValueRow]:
    """Per-asset book values under each asset's policy, by code."""
    assets = records.list_records(
        store, EquipmentAsset,
        f"SELECT {ASSET_COLUMNS} FROM equipment_assets ORDER BY code")
    rows = []
    for asset in assets:
        if asset.status == "disposed" and not include_disposed:
            continue
        policy = get_policy(store, asset.id)
        book = book_value_on(store, asset, as_of)
        rows.append(BookValueRow(
            asset_code=asset.code, category=asset.category, status=asset.status,
            method=policy.method if policy else "straight_line",
            cost_cents=asset.cost_cents,
            accumulated_cents=asset.cost_cents - book,
            book_value_cents=book, salvage_cents=asset.salvage_cents))
    return rows


class WriteOff(NamedTuple):
    id: int
    asset_id: int
    method: str
    disposed_on: date
    book_value_cents: int
    proceeds_cents: int
    gain_loss_cents: int
    recorded_by: str


WRITE_OFF_COLUMNS = (
    "id, asset_id, method, disposed_on, book_value_cents,"
    " proceeds_cents, gain_loss_cents, recorded_by"
)


def get_write_off(store: Store, asset_id: int) -> WriteOff | None:
    get_asset(store, asset_id)
    row = store.query_one(
        f"SELECT {WRITE_OFF_COLUMNS} FROM asset_write_offs WHERE asset_id = ?",
        (asset_id,))
    return records.from_row(WriteOff, row) if row is not None else None


def record_write_off(store: Store, *, actor: str, asset: EquipmentAsset,
                     disposed_on: date, proceeds_cents: int) -> WriteOff:
    """Freeze book value and gain/loss; caller owns the transaction."""
    policy = get_policy(store, asset.id)
    book = book_value_on(store, asset, disposed_on)
    write_off_id = records.insert_fields(store, "asset_write_offs", {
        "asset_id": asset.id,
        "method": policy.method if policy else "straight_line",
        "disposed_on": disposed_on.isoformat(),
        "book_value_cents": book,
        "proceeds_cents": proceeds_cents,
        "gain_loss_cents": proceeds_cents - book,
        "recorded_by": actor,
    })
    records.audit_change(store, actor, "asset.write_off", "asset", asset.id,
                         f"{asset.code}:book={book}:gain_loss={proceeds_cents - book}")
    row = store.query_one(
        f"SELECT {WRITE_OFF_COLUMNS} FROM asset_write_offs WHERE id = ?",
        (write_off_id,))
    if row is None:  # pragma: no cover - just inserted
        raise ConflictError(f"write-off {write_off_id} missing after insert")
    return records.from_row(WriteOff, row)
