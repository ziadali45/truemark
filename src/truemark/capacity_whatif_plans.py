"""Saved capacity what-if plans: named lever bundles, decided.

A plan pins extra minutes, an availability uplift, and an
optional demand multiplier against one scenario.
"""

from datetime import date
from decimal import Decimal
from typing import NamedTuple

from truemark import records, validation
from truemark.capacity_sim import get_scenario
from truemark.dates import parse_date
from truemark.errors import ValidationError
from truemark.store import Store

_COLUMNS = (
    "id, code, scenario_id, name, extra_minutes_per_week, available_pct,"
    " demand_multiplier, status, created_on, created_by, decided_on,"
    " decision_note, note"
)
STATUSES = ("draft", "adopted", "discarded")


class WhatIfPlan(NamedTuple):
    id: int
    code: str
    scenario_id: int
    name: str
    extra_minutes_per_week: int
    available_pct: Decimal
    demand_multiplier: Decimal | None
    status: str
    created_on: date
    created_by: str
    decided_on: date | None
    decision_note: str
    note: str


def create_plan(
    store: Store,
    *,
    actor: str,
    code: str,
    scenario_id: int,
    name: str,
    extra_minutes_per_week: int = 0,
    available_pct: str = "0",
    demand_multiplier: str | None = None,
    created_on: str | None = None,
    note: str | None = None,
) -> WhatIfPlan:
    """Save one lever bundle as a draft plan against a scenario."""
    cleaned = validation.require_code("code", code)
    title = validation.require_text("name", name, max_length=120)
    if isinstance(extra_minutes_per_week, bool) or not 0 <= extra_minutes_per_week <= 100800:
        raise ValidationError("extra_minutes_per_week must be between 0 and 100800")
    uplift = validation.parse_decimal("available_pct", available_pct)
    if not Decimal("-90") <= uplift <= Decimal("500"):
        raise ValidationError("available_pct must be between -90 and 500")
    multiplier = None
    if demand_multiplier is not None:
        multiplier = validation.parse_decimal("demand_multiplier", demand_multiplier)
        if not 0 < multiplier <= 10:
            raise ValidationError("demand_multiplier must be above 0 and at most 10")
    if extra_minutes_per_week == 0 and uplift == 0 and multiplier is None:
        raise ValidationError("a what-if plan must move at least one lever")
    day = parse_date("created_on", created_on) if created_on else date.today()
    fields: dict[str, object] = dict(
        scenario_id=scenario_id,
        name=title,
        extra_minutes_per_week=extra_minutes_per_week,
        available_pct=validation.decimal_text(uplift),
        demand_multiplier=validation.decimal_text(multiplier) if multiplier else None,
        created_on=day.isoformat(),
        created_by=actor.strip(),
        note=validation.optional_text("note", note),
    )
    with store.mutation(actor) as actor:
        get_scenario(store, scenario_id)
        head = (store, actor, "capacity_whatifs", "capacity what-if plan", "capacity_whatif")
        plan_id = records.create_coded(*head, cleaned, fields)
    return get_plan(store, plan_id)


def get_plan(store: Store, plan_id: int) -> WhatIfPlan:
    head = (store, WhatIfPlan, "capacity_whatifs", _COLUMNS)
    return records.get_record(*head, plan_id, "capacity what-if plan")


def list_plans(
    store: Store,
    *,
    scenario_id: int | None = None,
    status: str | None = None,
    limit: int | None = None,
    offset: int = 0,
) -> list[WhatIfPlan]:
    """Plans in code order, optionally for one scenario/status."""
    if status is not None:
        records.validate_status("capacity what-if plan", status, STATUSES)
    if scenario_id is not None:
        get_scenario(store, scenario_id)
    filters = [("scenario_id", scenario_id), ("status", status)]
    head = (store, WhatIfPlan, "capacity_whatifs", _COLUMNS, filters, "code")
    return records.list_filtered(*head, (limit, offset))
