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

from truemark.assets import ASSET_COLUMNS, EquipmentAsset
from truemark.dates import add_months, parse_date
from truemark.records import list_records
from truemark.store import Store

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
    placeholders = ", ".join("?" for _ in SCORED_STATUSES)
    assets = list_records(
        store,
        EquipmentAsset,
        f"SELECT {ASSET_COLUMNS} FROM equipment_assets"
        f" WHERE status IN ({placeholders}) ORDER BY code",
        SCORED_STATUSES,
    )
    maintenance = _maintenance_12m(store, day)
    scores = [_score_asset(asset, day, *maintenance.get(asset.id, (0, 0))) for asset in assets]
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
