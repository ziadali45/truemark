"""Equipment replacement planning: score, schedule, budget, plan.

An asset earns replacement by evidence, not by birthday alone.
The score weighs age against useful life (40), maintenance spend
in the last twelve months against acquisition cost (25), how
often it went into maintenance in that year (20), and whether it
is sitting in maintenance now (15). Scores tier into replace_now,
plan, monitor and healthy. The schedule projects each asset's
end-of-life date (pulled to today when the score says the asset
is already failing), and the budget rollup prices like-for-like
replacement at acquisition cost by year and category. A plan
freezes the score that justified it.
"""

from datetime import date, timedelta
from decimal import Decimal
from typing import NamedTuple

from truemark import records
from truemark.assets import ASSET_COLUMNS, EquipmentAsset, get_asset
from truemark.dates import add_months, parse_date
from truemark.errors import ConflictError, ValidationError
from truemark.money import require_cents
from truemark.records import list_records
from truemark.store import Store
from truemark.validation import optional_text, require_choice, require_code

SCORED_STATUSES = ("in_service", "maintenance")


class ReplacementScore(NamedTuple):
    asset_id: int
    asset_code: str
    category: str
    status: str
    age_months: int
    useful_life_months: int
    age_ratio_pct: Decimal
    maintenance_events_12m: int
    maintenance_cost_12m_cents: int
    book_value_cents: int
    score: int
    tier: str


def _tier(score: int) -> str:
    if score >= 70:
        return "replace_now"
    if score >= 45:
        return "plan"
    if score >= 25:
        return "monitor"
    return "healthy"


def _maintenance_12m(store: Store, day: date) -> dict[int, tuple[int, int]]:
    """Maintenance starts and their cost per asset, last 12 months."""
    since = (day - timedelta(days=365)).isoformat()
    rows = store.query_all(
        "SELECT asset_id, COUNT(*) AS events, COALESCE(SUM(cost_cents), 0) AS cost"
        " FROM asset_events WHERE kind = 'maintenance_start'"
        " AND occurred_on BETWEEN ? AND ? GROUP BY asset_id",
        (since, day.isoformat()),
    )
    return {int(row["asset_id"]): (int(row["events"]), int(row["cost"])) for row in rows}


def _score_asset(
    asset: EquipmentAsset, day: date, events: int, maintenance_cost: int
) -> ReplacementScore:
    age = asset.age_months(day)
    age_ratio = Decimal(age) / Decimal(asset.useful_life_months)
    age_points = min(age_ratio, Decimal("1.25")) / Decimal("1.25") * 40
    cost_ratio = (
        Decimal(maintenance_cost) / Decimal(asset.cost_cents) if asset.cost_cents else Decimal(0)
    )
    cost_points = min(cost_ratio, Decimal(1)) * 25
    event_points = Decimal(min(events, 6)) / Decimal(6) * 20
    status_points = Decimal(15) if asset.status == "maintenance" else Decimal(0)
    total = age_points + cost_points + event_points + status_points
    score = int(total.to_integral_value(rounding="ROUND_HALF_UP"))
    return ReplacementScore(
        asset_id=asset.id,
        asset_code=asset.code,
        category=asset.category,
        status=asset.status,
        age_months=age,
        useful_life_months=asset.useful_life_months,
        age_ratio_pct=(age_ratio * 100).quantize(Decimal("0.1")),
        maintenance_events_12m=events,
        maintenance_cost_12m_cents=maintenance_cost,
        book_value_cents=asset.book_value_cents(day),
        score=score,
        tier=_tier(score),
    )


def replacement_scores(store: Store, *, as_of: str) -> list[ReplacementScore]:
    """Every in-service or maintenance asset scored, worst first."""
    day = parse_date("as_of", as_of)
    scores = [score for _asset, score in _scored_assets(store, day)]
    return sorted(scores, key=lambda item: (-item.score, item.asset_code))


def score_asset(store: Store, asset: EquipmentAsset, *, as_of: str) -> ReplacementScore:
    """One asset's score on a day, whatever its status."""
    day = parse_date("as_of", as_of)
    events, cost = _maintenance_12m(store, day).get(asset.id, (0, 0))
    return _score_asset(asset, day, events, cost)


def projected_replacement_on(asset: EquipmentAsset, score: ReplacementScore, day: date) -> date:
    """End of useful life, pulled to today for a failing asset."""
    end_of_life = add_months(asset.acquired_on, asset.useful_life_months)
    if score.tier == "replace_now" and end_of_life < day:
        return day
    return end_of_life


class ReplacementDue(NamedTuple):
    asset_code: str
    category: str
    tier: str
    score: int
    replace_on: date
    estimated_cost_cents: int
    book_value_cents: int


class BudgetYear(NamedTuple):
    year: int
    assets_due: int
    estimated_cents: int
    cumulative_cents: int


class BudgetCategory(NamedTuple):
    category: str
    assets_due: int
    estimated_cents: int


def _scored_assets(store: Store, day: date) -> list[tuple[EquipmentAsset, ReplacementScore]]:
    placeholders = ", ".join("?" for _ in SCORED_STATUSES)
    assets = list_records(
        store,
        EquipmentAsset,
        f"SELECT {ASSET_COLUMNS} FROM equipment_assets"
        f" WHERE status IN ({placeholders}) ORDER BY code",
        SCORED_STATUSES,
    )
    maintenance = _maintenance_12m(store, day)
    return [
        (asset, _score_asset(asset, day, *maintenance.get(asset.id, (0, 0)))) for asset in assets
    ]


def replacement_schedule(
    store: Store, *, as_of: str, horizon_months: int = 36
) -> list[ReplacementDue]:
    """Assets due inside the horizon (or already overdue), by date.

    The estimate is like-for-like at acquisition cost: the honest
    placeholder until a quotation replaces it in a plan.
    """
    day = parse_date("as_of", as_of)
    if isinstance(horizon_months, bool) or not 1 <= horizon_months <= 240:
        raise ValidationError(f"horizon_months must be between 1 and 240, got {horizon_months!r}")
    horizon = add_months(day, horizon_months)
    due: list[ReplacementDue] = []
    for asset, score in _scored_assets(store, day):
        replace_on = projected_replacement_on(asset, score, day)
        if replace_on > horizon:
            continue
        due.append(
            ReplacementDue(
                asset_code=asset.code,
                category=asset.category,
                tier=score.tier,
                score=score.score,
                replace_on=replace_on,
                estimated_cost_cents=asset.cost_cents,
                book_value_cents=score.book_value_cents,
            )
        )
    return sorted(due, key=lambda item: (item.replace_on, -item.score, item.asset_code))


def budget_rollup(store: Store, *, as_of: str, horizon_months: int = 36) -> list[BudgetYear]:
    """Replacement spend by calendar year, with a running total."""
    schedule = replacement_schedule(store, as_of=as_of, horizon_months=horizon_months)
    by_year: dict[int, list[int]] = {}
    for item in schedule:
        bucket = by_year.setdefault(item.replace_on.year, [0, 0])
        bucket[0] += 1
        bucket[1] += item.estimated_cost_cents
    rollup: list[BudgetYear] = []
    cumulative = 0
    for year in sorted(by_year):
        count, cents = by_year[year]
        cumulative += cents
        rollup.append(BudgetYear(year, count, cents, cumulative))
    return rollup


def budget_by_category(
    store: Store, *, as_of: str, horizon_months: int = 36
) -> list[BudgetCategory]:
    """Replacement spend inside the horizon, grouped by category."""
    schedule = replacement_schedule(store, as_of=as_of, horizon_months=horizon_months)
    by_category: dict[str, list[int]] = {}
    for item in schedule:
        bucket = by_category.setdefault(item.category, [0, 0])
        bucket[0] += 1
        bucket[1] += item.estimated_cost_cents
    return sorted(
        (
            BudgetCategory(category, count, cents)
            for category, (count, cents) in by_category.items()
        ),
        key=lambda item: (-item.estimated_cents, item.category),
    )


PLAN_STATUSES = ("planned", "approved", "deferred", "completed", "cancelled")
_PLAN_TRANSITIONS = {
    "planned": ("approved", "deferred", "cancelled"),
    "approved": ("completed", "deferred", "cancelled"),
    "deferred": ("planned", "cancelled"),
    "completed": (),
    "cancelled": (),
}


class ReplacementPlan(NamedTuple):
    id: int
    code: str
    asset_id: int
    planned_on: date
    budget_cents: int
    score_at_plan: int
    status: str
    created_by: str
    created_on: date
    decided_by: str
    decided_on: date | None
    note: str


_PLAN_COLUMNS = (
    "id, code, asset_id, planned_on, budget_cents, score_at_plan, status,"
    " created_by, created_on, decided_by, decided_on, note"
)


def create_plan(
    store: Store,
    *,
    actor: str,
    code: str,
    asset_id: int,
    planned_on: str,
    budget_cents: int,
    created_on: str,
    note: str | None = None,
) -> ReplacementPlan:
    """Plan one asset's replacement, freezing today's score.

    One open (planned or approved) plan per asset: a second plan
    would double-count the same replacement in the budget.
    """
    cleaned = require_code("code", code)
    planned = parse_date("planned_on", planned_on)
    created = parse_date("created_on", created_on)
    if planned < created:
        raise ValidationError(f"planned_on {planned} is before created_on {created}")
    budget = require_cents("budget", budget_cents)
    with store.mutation(actor) as actor:
        asset = get_asset(store, asset_id)
        if asset.status == "disposed":
            raise ConflictError(f"asset {asset.code} is disposed; nothing to replace")
        open_row = store.query_one(
            "SELECT code FROM replacement_plans WHERE asset_id = ?"
            " AND status IN ('planned', 'approved')",
            (asset_id,),
        )
        if open_row is not None:
            raise ConflictError(
                f"asset {asset.code} already has open replacement plan {open_row['code']}"
            )
        score = score_asset(store, asset, as_of=created_on)
        plan_id = records.create_coded(
            store,
            actor,
            "replacement_plans",
            "replacement plan",
            "replacement_plan",
            cleaned,
            {
                "asset_id": asset_id,
                "planned_on": planned.isoformat(),
                "budget_cents": budget,
                "score_at_plan": score.score,
                "created_by": actor,
                "created_on": created.isoformat(),
                "note": optional_text("note", note),
            },
        )
    return get_plan(store, plan_id)


def get_plan(store: Store, plan_id: int) -> ReplacementPlan:
    return records.get_record(
        store, ReplacementPlan, "replacement_plans", _PLAN_COLUMNS, plan_id, "replacement plan"
    )


def list_plans(
    store: Store,
    *,
    status: str | None = None,
    limit: int | None = None,
    offset: int = 0,
) -> list[ReplacementPlan]:
    records.validate_status("replacement plan", status, PLAN_STATUSES)
    return records.list_filtered(
        store,
        ReplacementPlan,
        "replacement_plans",
        _PLAN_COLUMNS,
        [("status", status)],
        "planned_on, code",
        (limit, offset),
    )



def transition_plan(
    store: Store,
    *,
    actor: str,
    plan_id: int,
    target: str,
    on: str,
    note: str | None = None,
) -> ReplacementPlan:
    """Approve, defer, complete or cancel a plan, with the decision kept."""
    require_choice("target", target, PLAN_STATUSES)
    day = parse_date("on", on)
    with store.mutation(actor) as actor:
        plan = get_plan(store, plan_id)
        if target not in _PLAN_TRANSITIONS[plan.status]:
            allowed = ", ".join(_PLAN_TRANSITIONS[plan.status]) or "none (terminal)"
            raise ConflictError(
                f"replacement plan {plan.code} is {plan.status}; cannot move to "
                f"{target}; allowed: {allowed}"
            )
        if day < plan.created_on:
            raise ConflictError(f"on {day} is before created_on {plan.created_on}")
        records.update_fields(
            store,
            "replacement_plans",
            plan_id,
            {
                "status": target,
                "decided_by": actor,
                "decided_on": day.isoformat(),
                "note": optional_text("note", note) or plan.note,
            },
        )
        records.audit_change(
            store, actor, f"replacement_plan.{target}", "replacement_plan", plan_id, plan.code
        )
    return get_plan(store, plan_id)
