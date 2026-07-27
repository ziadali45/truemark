"""Consumables analytics: waste, dead stock and price drift.

The stock report says what is on the shelf; analytics asks
what the shelf cost. Waste reads expiry and write-down
movements against receipts, dead stock names units nobody
has issued in months, and price drift compares the first
receipt cost with the latest so purchasing sees inflation
item by item instead of in the annual total.
"""

from typing import NamedTuple

from truemark.consumables import ConsumableItem, list_items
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

