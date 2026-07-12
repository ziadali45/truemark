"""Depreciation policies and monthly schedules for lab assets.

Two methods, both in integer cents and both landing exactly on
salvage at the end of useful life: straight-line spreads the
depreciable amount evenly (remainder in the final period), and
declining-balance charges a fixed annual rate on the opening
balance above salvage each month, with the final period taking
whatever remains so the book never drops below salvage. Assets
without a policy depreciate straight-line, as before.
"""

from datetime import date
from typing import NamedTuple

from truemark import records
from truemark.assets import EquipmentAsset, get_asset
from truemark.dates import add_months, parse_date
from truemark.errors import BlockedError, ConflictError, ValidationError
from truemark.store import Store
from truemark.validation import require_choice

METHODS = ("straight_line", "declining_balance")
POLICY_COLUMNS = "id, asset_id, method, annual_rate_bps, set_by, set_on"


class DepreciationPolicy(NamedTuple):
    id: int
    asset_id: int
    method: str
    annual_rate_bps: int
    set_by: str
    set_on: date


def get_policy(store: Store, asset_id: int) -> DepreciationPolicy | None:
    get_asset(store, asset_id)
    return records.get_optional(
        store,
        DepreciationPolicy,
        "asset_depreciation_policies",
        POLICY_COLUMNS,
        "asset_id",
        asset_id,
    )


def require_policy(store: Store, asset_id: int) -> DepreciationPolicy:
    """The asset's depreciation policy, or a refusal naming the gap."""
    policy = get_policy(store, asset_id)
    if policy is None:
        raise BlockedError(f"asset {asset_id} has no depreciation policy recorded")
    return policy


def set_policy(
    store: Store, *, actor: str, asset_id: int, method: str, annual_rate_bps: int = 0, set_on: str
) -> DepreciationPolicy:
    """Set or replace an asset's depreciation method (audited)."""
    require_choice("method", method, METHODS)
    day = parse_date("set_on", set_on)
    if method == "declining_balance" and not 1 <= annual_rate_bps <= 10000:
        raise ValidationError("declining_balance needs annual_rate_bps in 1..10000")
    if method == "straight_line" and annual_rate_bps != 0:
        raise ValidationError("straight_line takes no annual_rate_bps")
    with store.mutation(actor) as actor:
        asset = get_asset(store, asset_id)
        if asset.status == "disposed":
            raise ConflictError(f"asset {asset.code} is disposed; policy is frozen")
        if day < asset.acquired_on:
            raise ValidationError(f"set_on {day} is before acquired_on {asset.acquired_on}")
        existing = get_policy(store, asset_id)
        fields = {
            "method": method,
            "annual_rate_bps": annual_rate_bps,
            "set_by": actor,
            "set_on": day.isoformat(),
        }
        if existing is None:
            records.insert_fields(
                store, "asset_depreciation_policies", {"asset_id": asset_id, **fields}
            )
        else:
            records.update_fields(store, "asset_depreciation_policies", existing.id, fields)
        records.audit_change(
            store,
            actor,
            "asset.depreciation_policy",
            "asset",
            asset_id,
            f"{asset.code}:{method}:{annual_rate_bps}",
        )
    policy = get_policy(store, asset_id)
    if policy is None:  # pragma: no cover - just written in this transaction
        raise ConflictError(f"depreciation policy missing for asset {asset_id}")
    return policy


class SchedulePeriod(NamedTuple):
    period: int
    period_end: date
    opening_cents: int
    charge_cents: int
    accumulated_cents: int
    closing_cents: int


def depreciation_schedule(
    asset: EquipmentAsset, method: str, annual_rate_bps: int = 0
) -> list[SchedulePeriod]:
    """Monthly schedule from acquisition to salvage over useful life."""
    require_choice("method", method, METHODS)
    depreciable = asset.cost_cents - asset.salvage_cents
    opening, accumulated = asset.cost_cents, 0
    schedule = []
    for period in range(1, asset.useful_life_months + 1):
        if period == asset.useful_life_months:
            charge = opening - asset.salvage_cents
        elif method == "straight_line":
            # Cumulative-target form matches EquipmentAsset.book_value_cents.
            charge = depreciable * period // asset.useful_life_months - accumulated
        else:
            charge = (opening - asset.salvage_cents) * annual_rate_bps // 120000
        accumulated += charge
        schedule.append(
            SchedulePeriod(
                period=period,
                period_end=add_months(asset.acquired_on, period),
                opening_cents=opening,
                charge_cents=charge,
                accumulated_cents=accumulated,
                closing_cents=opening - charge,
            )
        )
        opening -= charge
    return schedule


def asset_schedule(store: Store, asset_id: int) -> list[SchedulePeriod]:
    asset = get_asset(store, asset_id)
    policy = get_policy(store, asset_id)
    if policy is None:
        return depreciation_schedule(asset, "straight_line")
    return depreciation_schedule(asset, policy.method, policy.annual_rate_bps)


def book_value_on(store: Store, asset: EquipmentAsset, as_of: date) -> int:
    """Book value under the asset's policy at a date (salvage floor)."""
    policy = get_policy(store, asset.id)
    if policy is None or policy.method == "straight_line":
        return asset.book_value_cents(as_of)
    elapsed = min(asset.age_months(as_of), asset.useful_life_months)
    if elapsed == 0:
        return asset.cost_cents
    return depreciation_schedule(asset, policy.method, policy.annual_rate_bps)[
        elapsed - 1
    ].closing_cents
