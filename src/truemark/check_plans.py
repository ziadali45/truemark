"""Intermediate check plans for standards and equipment assets.

Between full calibrations, a reference standard or a piece of
equipment is checked against a known value on a fixed interval
(ISO/IEC 17025 intermediate checks). A plan names exactly one
target, how often it is checked, the method used, and the largest
deviation from the expected value that still counts as passing.
Results and quarantine live in check_results; this module owns the
plan itself and the due-date arithmetic derived from it. A plan
never edits its target: a failed check quarantines through the
register in check_results, leaving the standard's own calibration
interval and the asset's lifecycle status untouched.
"""

from datetime import date
from decimal import Decimal
from typing import NamedTuple

from truemark.assets import get_asset
from truemark.dates import parse_date
from truemark.errors import ConflictError, ValidationError
from truemark.records import create_coded, get_record, list_filtered
from truemark.standards import get_standard
from truemark.store import Store
from truemark.validation import (
    decimal_text,
    optional_text,
    parse_positive_decimal,
    require_code,
    require_positive_int,
    require_text,
)

PLAN_COLUMNS = (
    "id, code, standard_id, asset_id, interval_days, acceptance_limit, unit, "
    "method, starts_on, active, created_by, note"
)


class CheckPlan(NamedTuple):
    id: int
    code: str
    standard_id: int | None
    asset_id: int | None
    interval_days: int
    acceptance_limit: Decimal
    unit: str
    method: str
    starts_on: date
    active: bool
    created_by: str
    note: str = ""

    @property
    def target_kind(self) -> str:
        return "standard" if self.standard_id is not None else "asset"

    @property
    def target_id(self) -> int:
        chosen = self.standard_id if self.standard_id is not None else self.asset_id
        assert chosen is not None  # schema CHECK guarantees exactly one target
        return chosen


def _check_target(store: Store, standard_id: int | None, asset_id: int | None) -> None:
    """Exactly one target, and it must still be usable equipment."""
    if (standard_id is None) == (asset_id is None):
        raise ValidationError("a check plan needs exactly one of standard_id or asset_id")
    if standard_id is not None and not get_standard(store, standard_id).active:
        raise ConflictError(f"reference standard {standard_id} is retired")
    if asset_id is not None:
        asset = get_asset(store, asset_id)
        if asset.status in ("retired", "disposed"):
            raise ConflictError(f"asset {asset.code} is {asset.status}")


def create_plan(
    store: Store,
    *,
    actor: str,
    code: str,
    interval_days: int,
    acceptance_limit: str,
    unit: str,
    method: str,
    starts_on: str,
    standard_id: int | None = None,
    asset_id: int | None = None,
    note: str | None = None,
) -> CheckPlan:
    """Register a recurring intermediate check for one target."""
    cleaned = require_code("code", code)
    interval = require_positive_int("interval_days", interval_days, maximum=3650)
    limit = parse_positive_decimal("acceptance_limit", acceptance_limit)
    fields = {
        "standard_id": standard_id,
        "asset_id": asset_id,
        "interval_days": interval,
        "acceptance_limit": decimal_text(limit),
        "unit": require_text("unit", unit, max_length=32),
        "method": require_text("method", method, max_length=200),
        "starts_on": parse_date("starts_on", starts_on).isoformat(),
        "note": optional_text("note", note),
    }
    with store.mutation(actor) as actor:
        _check_target(store, standard_id, asset_id)
        plan_id = create_coded(
            store,
            actor,
            "check_plans",
            "check plan",
            "check_plan",
            cleaned,
            {**fields, "created_by": actor},
            audit_action="check.plan_create",
            audit_detail=f"{cleaned}:every {interval}d within {limit} {fields['unit']}",
        )
    return get_plan(store, plan_id)


def get_plan(store: Store, plan_id: int) -> CheckPlan:
    return get_record(store, CheckPlan, "check_plans", PLAN_COLUMNS, plan_id, "check plan")


def list_plans(
    store: Store,
    *,
    standard_id: int | None = None,
    asset_id: int | None = None,
    active_only: bool = False,
    limit: int | None = None,
    offset: int = 0,
) -> list[CheckPlan]:
    filters = [
        ("standard_id", standard_id),
        ("asset_id", asset_id),
        ("active", 1 if active_only else None),
    ]
    return list_filtered(
        store, CheckPlan, "check_plans", PLAN_COLUMNS, filters, "code", page=(limit, offset)
    )
