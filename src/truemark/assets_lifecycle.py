"""Asset status transitions, disposal and register totals."""

from truemark import records
from truemark.assets import (
    ASSET_COLUMNS,
    DISPOSAL_METHODS,
    STATUSES,
    EquipmentAsset,
    get_asset,
    record_asset_event,
)
from truemark.assets_depreciation_report import record_write_off
from truemark.dates import parse_date
from truemark.errors import ConflictError
from truemark.money import require_cents
from truemark.store import Store
from truemark.validation import optional_text, require_choice

_TRANSITIONS = {
    "maintenance": ("in_service", "maintenance_start"),
    "in_service": ("maintenance", "maintenance_end"),
    "retired": ("in_service", "retired"),
}


def list_assets(
    store: Store,
    *,
    status: str | None = None,
    category: str | None = None,
    limit: int | None = None,
    offset: int = 0,
) -> list[EquipmentAsset]:
    records.validate_status("asset", status, STATUSES)
    return records.list_filtered(
        store,
        EquipmentAsset,
        "equipment_assets",
        ASSET_COLUMNS,
        [("status", status), ("category", category)],
        "code",
        page=(limit, offset),
    )


def transition_asset(
    store: Store,
    *,
    actor: str,
    asset_id: int,
    target: str,
    on: str,
    note: str | None = None,
    cost_cents: int = 0,
) -> EquipmentAsset:
    """Move an asset to maintenance, back to service, or retirement.

    Returning to service is refused while an intermediate-check
    quarantine is open against the asset, even from maintenance:
    the register, not the workshop, decides when it is trusted.
    Maintenance and retirement remain available while quarantined.
    """
    if target not in _TRANSITIONS:
        raise ConflictError(f"asset cannot transition to {target!r} directly")
    expected, event_kind = _TRANSITIONS[target]
    day = parse_date("on", on)
    cost = require_cents("cost", cost_cents)
    with store.mutation(actor) as actor:
        asset = get_asset(store, asset_id)
        records.require_status("asset", asset.code, asset.status, expected)
        if target == "in_service":
            open_row = store.query_one(
                "SELECT id FROM check_quarantines WHERE asset_id = ? AND status = 'open'",
                (asset_id,),
            )
            if open_row is not None:
                raise ConflictError(
                    f"asset {asset.code} is quarantined after a failed intermediate "
                    "check and cannot return to service until released"
                )
        if day < asset.acquired_on:
            raise ConflictError(f"on {day} is before acquired_on {asset.acquired_on}")
        records.update_fields(store, "equipment_assets", asset_id, {"status": target})
        record_asset_event(
            store,
            asset_id=asset_id,
            kind=event_kind,
            occurred_on=day,
            actor=actor,
            note=optional_text("note", note),
            cost_cents=cost,
        )
        records.audit_change(store, actor, f"asset.{target}", "asset", asset_id, asset.code)
    return get_asset(store, asset_id)


def dispose_asset(
    store: Store,
    *,
    actor: str,
    asset_id: int,
    method: str,
    disposed_on: str,
    proceeds_cents: int = 0,
    note: str | None = None,
) -> EquipmentAsset:
    """Dispose of a retired or in-service asset; disposal is terminal."""
    require_choice("method", method, DISPOSAL_METHODS)
    day = parse_date("disposed_on", disposed_on)
    proceeds = require_cents("proceeds", proceeds_cents)
    with store.mutation(actor) as actor:
        asset = get_asset(store, asset_id)
        if asset.status == "disposed":
            raise ConflictError(f"asset {asset.code} is already disposed")
        if asset.status == "maintenance":
            raise ConflictError(f"asset {asset.code} is in maintenance; return it first")
        if day < asset.acquired_on:
            raise ConflictError(f"disposed_on {day} is before acquired_on {asset.acquired_on}")
        records.update_fields(
            store,
            "equipment_assets",
            asset_id,
            {
                "status": "disposed",
                "disposed_on": day.isoformat(),
                "disposal_method": method,
                "disposal_proceeds_cents": proceeds,
            },
        )
        record_asset_event(
            store,
            asset_id=asset_id,
            kind="disposed",
            occurred_on=day,
            actor=actor,
            note=optional_text("note", note),
        )
        record_write_off(store, actor=actor, asset=asset, disposed_on=day,
                         proceeds_cents=proceeds)
        records.audit_change(store, actor, "asset.disposed", "asset", asset_id, asset.code)
    return get_asset(store, asset_id)
