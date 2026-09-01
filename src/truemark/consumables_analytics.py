"""Consumables analytics: waste, dead stock and price drift.

The stock report says what is on the shelf; analytics asks
what the shelf cost. Waste reads expiry and write-down
movements against receipts, dead stock names units nobody
has issued in months, and price drift compares the first
receipt cost with the latest so purchasing sees inflation
item by item instead of in the annual total.

The waste verdict separates expiry from write-down because
they have different owners: expiry is purchasing buying
ahead of demand, write-down is the bench discovering damage
late. Dead stock is judged on issue history, never on
receipts, so a fresh delivery cannot disguise a shelf that
has not moved since the previous audit cycle.
"""

from datetime import date
from typing import NamedTuple

from truemark.consumables import ConsumableItem, list_items
from truemark.dates import parse_date
from truemark.errors import ValidationError
from truemark.store import Store


def _items(store: Store) -> dict[int, ConsumableItem]:
    return {item.id: item for item in list_items(store, limit=None)}


class MovementMix(NamedTuple):
    kind: str
    movements: int
    units: int
    items_touched: int
    latest_on: str | None
    verdict: str


def movement_mix(store: Store) -> list[MovementMix]:
    """Ledger volume per movement kind.

    A healthy ledger is mostly receipts and issues. When
    adjustments rival issues, the shelf count is being
    corrected more often than it is being used, which is a
    counting problem wearing a stock problem's clothes.
    """
    rows = store.query_all(
        "SELECT kind, COUNT(*) AS n, SUM(ABS(quantity)) AS units,"
        " COUNT(DISTINCT item_id) AS items, MAX(occurred_on) AS latest"
        " FROM consumable_movements GROUP BY kind"
    )
    by_kind = {str(row["kind"]): row for row in rows}
    issues = int(by_kind["issue"]["n"]) if "issue" in by_kind else 0
    mix: list[MovementMix] = []
    for kind in ("receive", "issue", "adjust", "expire"):
        row = by_kind.get(kind)
        count = int(row["n"]) if row else 0
        if kind == "adjust" and issues and count * 2 >= issues:
            verdict = "corrections rival usage"
        elif kind == "expire" and count:
            verdict = "stock is dying on the shelf"
        elif count == 0:
            verdict = "never recorded"
        else:
            verdict = "ordinary ledger traffic"
        mix.append(
            MovementMix(
                kind=kind,
                movements=count,
                units=int(row["units"]) if row and row["units"] is not None else 0,
                items_touched=int(row["items"]) if row else 0,
                latest_on=str(row["latest"]) if row and row["latest"] else None,
                verdict=verdict,
            )
        )
    return mix


class WasteRow(NamedTuple):
    code: str
    received: int
    expired: int
    written_down: int
    waste_pct: float | None
    verdict: str


def waste_profile(store: Store) -> list[WasteRow]:
    """Expired and written-down units against receipts, per item.

    Waste over a tenth of everything ever received means
    ordering or storage, not bad luck; the verdict separates
    expiry waste (bought too much, too early) from write-downs
    (counted wrong, damaged, or quietly taken).
    """
    items = _items(store)
    rows = store.query_all(
        "SELECT item_id,"
        " SUM(CASE WHEN kind = 'receive' THEN quantity ELSE 0 END) AS received,"
        " SUM(CASE WHEN kind = 'expire' THEN -quantity ELSE 0 END) AS expired,"
        " SUM(CASE WHEN kind = 'adjust' AND quantity < 0 THEN -quantity ELSE 0 END)"
        " AS written_down FROM consumable_movements GROUP BY item_id"
    )
    waste: list[WasteRow] = []
    for row in rows:
        item = items.get(int(row["item_id"]))
        if item is None:
            continue
        received = int(row["received"] or 0)
        expired = int(row["expired"] or 0)
        written = int(row["written_down"] or 0)
        pct = round(100.0 * (expired + written) / received, 1) if received else None
        if pct is not None and pct >= 25:
            verdict = "a quarter of receipts wasted"
        elif expired > written and expired:
            verdict = "expiry is the leak"
        elif written > expired and written:
            verdict = "write-downs are the leak"
        elif pct:
            verdict = "waste within tolerance"
        else:
            verdict = "no waste recorded"
        waste.append(
            WasteRow(
                code=item.code,
                received=received,
                expired=expired,
                written_down=written,
                waste_pct=pct,
                verdict=verdict,
            )
        )
    return sorted(waste, key=lambda row: (-(row.waste_pct or 0), row.code))


class DeadStock(NamedTuple):
    code: str
    balance: int
    last_issue_on: str | None
    days_since_issue: int | None
    verdict: str


def dead_stock(store: Store, *, as_of: str, quiet_days: int = 180) -> list[DeadStock]:
    """Stocked items nobody has issued for a long while."""
    if quiet_days < 30 or quiet_days > 1095:
        raise ValidationError("quiet_days must be between 30 and 1095")
    day = parse_date("as_of", as_of)
    items = _items(store)
    rows = store.query_all(
        "SELECT item_id, SUM(quantity) AS balance,"
        " MAX(CASE WHEN kind = 'issue' THEN occurred_on END) AS last_issue"
        " FROM consumable_movements GROUP BY item_id"
    )
    dead: list[DeadStock] = []
    for row in rows:
        balance = int(row["balance"] or 0)
        item = items.get(int(row["item_id"]))
        if balance <= 0 or item is None or not item.active:
            continue
        last = date.fromisoformat(str(row["last_issue"])) if row["last_issue"] else None
        quiet = (day - last).days if last else None
        if last is not None and quiet is not None and quiet < quiet_days:
            continue
        dead.append(
            DeadStock(
                code=item.code,
                balance=balance,
                last_issue_on=last.isoformat() if last else None,
                days_since_issue=quiet,
                verdict="never issued" if last is None else "shelf warmer",
            )
        )
    return sorted(
        dead,
        key=lambda row: (row.days_since_issue is not None, -(row.days_since_issue or 0), row.code),
    )


class PriceDrift(NamedTuple):
    code: str
    receipts: int
    first_cost_cents: int
    latest_cost_cents: int
    change_pct: float | None
    verdict: str


def price_drift(store: Store) -> list[PriceDrift]:
    """First against latest receipt cost, per item."""
    items = _items(store)
    rows = store.query_all(
        "SELECT item_id, unit_cost_cents FROM consumable_movements"
        " WHERE kind = 'receive' AND unit_cost_cents IS NOT NULL"
        " ORDER BY occurred_on, id"
    )
    costs: dict[int, list[int]] = {}
    for row in rows:
        costs.setdefault(int(row["item_id"]), []).append(int(row["unit_cost_cents"]))
    drift: list[PriceDrift] = []
    for item_id, series in costs.items():
        item = items.get(item_id)
        if item is None:
            continue
        first, latest = series[0], series[-1]
        change = round(100.0 * (latest - first) / first, 1) if first else None
        if len(series) == 1:
            verdict = "single receipt, no trend"
        elif change is not None and change >= 20:
            verdict = "renegotiate or substitute"
        elif change is not None and change <= -10:
            verdict = "cheaper than first bought"
        else:
            verdict = "price broadly stable"
        drift.append(
            PriceDrift(
                code=item.code,
                receipts=len(series),
                first_cost_cents=first,
                latest_cost_cents=latest,
                change_pct=change,
                verdict=verdict,
            )
        )
    return sorted(drift, key=lambda row: (-(row.change_pct or 0), row.code))


class JobConsumption(NamedTuple):
    code: str
    units_to_jobs: int
    jobs_served: int
    units_unattributed: int
    attributed_pct: float | None
    verdict: str


def job_consumption(store: Store) -> list[JobConsumption]:
    """Issued units traced to jobs against unattributed issues."""
    items = _items(store)
    rows = store.query_all(
        "SELECT item_id,"
        " SUM(CASE WHEN job_id IS NOT NULL THEN -quantity ELSE 0 END) AS to_jobs,"
        " COUNT(DISTINCT job_id) AS jobs,"
        " SUM(CASE WHEN job_id IS NULL THEN -quantity ELSE 0 END) AS loose"
        " FROM consumable_movements WHERE kind = 'issue' GROUP BY item_id"
    )
    usage: list[JobConsumption] = []
    for row in rows:
        item = items.get(int(row["item_id"]))
        if item is None:
            continue
        to_jobs = int(row["to_jobs"] or 0)
        loose = int(row["loose"] or 0)
        total = to_jobs + loose
        pct = round(100.0 * to_jobs / total, 1) if total else None
        if pct is not None and pct < 50:
            verdict = "mostly uncharged to jobs"
        elif loose:
            verdict = "some leakage"
        else:
            verdict = "fully attributed"
        usage.append(
            JobConsumption(
                code=item.code,
                units_to_jobs=to_jobs,
                jobs_served=int(row["jobs"] or 0),
                units_unattributed=loose,
                attributed_pct=pct,
                verdict=verdict,
            )
        )
    return sorted(usage, key=lambda row: (row.attributed_pct or 0, row.code))
