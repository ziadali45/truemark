"""Measurement equipment asset lifecycle.

Acquired at a cost, depreciated straight-line to salvage over
its useful life, maintained, retired and disposed of; every
status change writes a lifecycle event in the same transaction.
"""

from datetime import date
from typing import NamedTuple

from truemark import records
from truemark.dates import parse_date
from truemark.errors import ValidationError
from truemark.money import require_cents
from truemark.store import Store
from truemark.validation import optional_text, require_code, require_positive_int, require_text

STATUSES = ("in_service", "maintenance", "retired", "disposed")
DISPOSAL_METHODS = ("sold", "scrapped", "donated", "returned")


class EquipmentAsset(NamedTuple):
    id: int
    code: str
    name: str
    category: str
    serial: str
    supplier: str
    acquired_on: date
    cost_cents: int
    useful_life_months: int
    salvage_cents: int
    branch_id: int | None
    status: str
    disposed_on: date | None
    disposal_method: str
    disposal_proceeds_cents: int
    notes: str

    def age_months(self, as_of: date) -> int:
        months = (as_of.year - self.acquired_on.year) * 12 + as_of.month - self.acquired_on.month
        if as_of.day < self.acquired_on.day:
            months -= 1
        return max(0, months)

    def book_value_cents(self, as_of: date) -> int:
        """Straight-line book value, floored at salvage."""
        depreciable = self.cost_cents - self.salvage_cents
        elapsed = min(self.age_months(as_of), self.useful_life_months)
        return self.cost_cents - depreciable * elapsed // self.useful_life_months


ASSET_COLUMNS = (
    "id, code, name, category, serial, supplier, acquired_on, cost_cents, "
    "useful_life_months, salvage_cents, branch_id, status, disposed_on, "
    "disposal_method, disposal_proceeds_cents, notes"
)


def record_asset_event(
    store: Store,
    *,
    asset_id: int,
    kind: str,
    occurred_on: date,
    actor: str,
    note: str = "",
    cost_cents: int = 0,
) -> None:
    records.insert_fields(
        store,
        "asset_events",
        {
            "asset_id": asset_id,
            "kind": kind,
            "occurred_on": occurred_on.isoformat(),
            "recorded_by": actor,
            "note": note,
            "cost_cents": cost_cents,
        },
    )


def acquire_asset(
    store: Store,
    *,
    actor: str,
    code: str,
    name: str,
    category: str,
    acquired_on: str,
    cost_cents: int,
    useful_life_months: int,
    serial: str | None = None,
    supplier: str | None = None,
    salvage_cents: int = 0,
    branch_id: int | None = None,
    notes: str | None = None,
) -> EquipmentAsset:
    cleaned = require_code("code", code)
    day = parse_date("acquired_on", acquired_on)
    cost = require_cents("cost", cost_cents)
    salvage = require_cents("salvage", salvage_cents)
    if salvage > cost:
        raise ValidationError("salvage must not exceed cost")
    with store.mutation(actor) as actor:
        records.ensure_unique_code(store, "equipment_assets", cleaned, "asset")
        asset_id = records.insert_fields(
            store,
            "equipment_assets",
            {
                "code": cleaned,
                "name": require_text("name", name, max_length=200),
                "category": require_text("category", category, max_length=100),
                "serial": optional_text("serial", serial, max_length=100),
                "supplier": optional_text("supplier", supplier, max_length=200),
                "acquired_on": day.isoformat(),
                "cost_cents": cost,
                "useful_life_months": require_positive_int(
                    "useful_life_months", useful_life_months, maximum=600
                ),
                "salvage_cents": salvage,
                "branch_id": branch_id,
                "notes": optional_text("notes", notes),
            },
        )
        record_asset_event(store, asset_id=asset_id, kind="acquired", occurred_on=day, actor=actor)
        records.audit_created(
            store, actor=actor, entity_type="asset", entity_id=asset_id, code=cleaned
        )
    return get_asset(store, asset_id)


def get_asset(store: Store, asset_id: int) -> EquipmentAsset:
    return records.get_record(
        store, EquipmentAsset, "equipment_assets", ASSET_COLUMNS, asset_id, "asset"
    )
