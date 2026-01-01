"""Stock reports: low stock, expiry lots, valuation, reordering.

Expiry lots are netted FEFO: issues consume the earliest-expiring
receipt first, so a lot only reports what is still on the shelf.
The reorder report projects recent issue rates forward, so an
item that is not yet low but will run out inside the supplier
lead time is flagged before the shelf is empty.
"""

from datetime import date, timedelta
from typing import NamedTuple

from truemark.consumables import list_items
from truemark.dates import parse_date
from truemark.errors import ValidationError
from truemark.store import Store


class StockLine(NamedTuple):
    code: str
    name: str
    unit: str
    balance: int
    reorder_level: int
    low: bool
    last_unit_cost_cents: int | None
    value_cents: int


class StockSummary(NamedTuple):
    items: int
    low_items: int
    total_value_cents: int
    uncosted_items: int


class ExpiryLot(NamedTuple):
    code: str
    expires_on: date
    days_left: int
    quantity_remaining: int


def _balances(store: Store) -> dict[int, tuple[int, int | None]]:
    rows = store.query_all(
        "SELECT item_id, SUM(quantity) AS balance,"
        " (SELECT unit_cost_cents FROM consumable_movements r"
        "  WHERE r.item_id = m.item_id AND r.kind = 'receive'"
        "  AND r.unit_cost_cents IS NOT NULL"
        "  ORDER BY r.occurred_on DESC, r.id DESC LIMIT 1) AS last_cost"
        " FROM consumable_movements m GROUP BY item_id"
    )
    return {int(r["item_id"]): (int(r["balance"]), r["last_cost"]) for r in rows}


def stock_report(store: Store, *, branch_id: int | None = None) -> list[StockLine]:
    balances = _balances(store)
    lines = []
    for item in list_items(store, branch_id=branch_id, active_only=True):
        balance, last_cost = balances.get(item.id, (0, None))
        lines.append(
            StockLine(
                code=item.code,
                name=item.name,
                unit=item.unit,
                balance=balance,
                reorder_level=item.reorder_level,
                low=balance <= item.reorder_level,
                last_unit_cost_cents=last_cost,
                value_cents=balance * last_cost if last_cost is not None else 0,
            )
        )
    return lines


def low_stock(store: Store, *, branch_id: int | None = None) -> list[StockLine]:
    """Active items at or below reorder level, emptiest first."""
    lines = [line for line in stock_report(store, branch_id=branch_id) if line.low]
    return sorted(lines, key=lambda line: (line.balance - line.reorder_level, line.code))


def stock_summary(store: Store, *, branch_id: int | None = None) -> StockSummary:
    lines = stock_report(store, branch_id=branch_id)
    uncosted = [line for line in lines if line.balance > 0 and line.last_unit_cost_cents is None]
    return StockSummary(
        items=len(lines),
        low_items=sum(1 for line in lines if line.low),
        total_value_cents=sum(line.value_cents for line in lines),
        uncosted_items=len(uncosted),
    )


def _remaining_lots(store: Store, item_id: int) -> list[tuple[date | None, int]]:
    lots: list[tuple[date | None, int]] = []
    rows = store.query_all(
        "SELECT quantity, expires_on FROM consumable_movements"
        " WHERE item_id = ? ORDER BY occurred_on, id",
        (item_id,),
    )
    for row in rows:
        quantity = int(row["quantity"])
        if quantity > 0:
            expiry = date.fromisoformat(row["expires_on"]) if row["expires_on"] else None
            lots.append((expiry, quantity))
            continue
        owed = -quantity
        order = sorted(range(len(lots)), key=lambda i: (lots[i][0] is None, lots[i][0]))
        for index in order:
            if owed == 0:
                break
            expiry, held = lots[index]
            taken = min(held, owed)
            lots[index] = (expiry, held - taken)
            owed -= taken
    return [(expiry, held) for expiry, held in lots if held > 0]


def expiring_lots(store: Store, *, as_of: str, within_days: int = 30) -> list[ExpiryLot]:
    """Receipt lots expiring by as_of + within_days, still on hand."""
    on = parse_date("as_of", as_of)
    if within_days < 0:
        raise ValidationError("within_days must not be negative")
    horizon = on + timedelta(days=within_days)
    found = []
    for item in list_items(store, active_only=True):
        for expiry, remaining in _remaining_lots(store, item.id):
            if expiry is not None and expiry <= horizon:
                found.append(ExpiryLot(item.code, expiry, (expiry - on).days, remaining))
    return sorted(found, key=lambda lot: (lot.expires_on, lot.code))


class ReorderLine(NamedTuple):
    code: str
    name: str
    unit: str
    balance: int
    reorder_level: int
    issued_in_window: int
    days_of_cover: float | None
    suggested_qty: int
    estimated_cost_cents: int | None


def _issued_in_window(store: Store, *, start: date, end: date) -> dict[int, int]:
    rows = store.query_all(
        "SELECT item_id, SUM(-quantity) AS issued FROM consumable_movements"
        " WHERE kind = 'issue' AND occurred_on > ? AND occurred_on <= ?"
        " GROUP BY item_id",
        (start.isoformat(), end.isoformat()),
    )
    return {int(row["item_id"]): int(row["issued"]) for row in rows}


def reorder_report(
    store: Store,
    *,
    as_of: str,
    window_days: int = 90,
    lead_days: int = 14,
    branch_id: int | None = None,
) -> list[ReorderLine]:
    """Items to reorder now, most urgent (least cover) first.

    An item appears when it is at or below its reorder level, or
    when its recent issue rate would empty the shelf within the
    supplier lead time. The suggested quantity restores twice
    the reorder level or one lead time of usage, whichever is
    larger; cost uses the last receipt cost when known.
    """
    on = parse_date("as_of", as_of)
    if window_days < 1:
        raise ValidationError("window_days must be at least 1")
    if lead_days < 0:
        raise ValidationError("lead_days must not be negative")
    issued = _issued_in_window(store, start=on - timedelta(days=window_days), end=on)
    items = {item.code: item for item in list_items(store, branch_id=branch_id, active_only=True)}
    lines: list[ReorderLine] = []
    for stock in stock_report(store, branch_id=branch_id):
        used = issued.get(items[stock.code].id, 0)
        cover = round(stock.balance * window_days / used, 1) if used > 0 else None
        urgent = stock.low or (cover is not None and cover <= lead_days)
        if not urgent:
            continue
        lead_usage = -(-used * lead_days // window_days)
        suggested = max(2 * stock.reorder_level - stock.balance, lead_usage, 0)
        lines.append(
            ReorderLine(
                code=stock.code,
                name=stock.name,
                unit=stock.unit,
                balance=stock.balance,
                reorder_level=stock.reorder_level,
                issued_in_window=used,
                days_of_cover=cover,
                suggested_qty=suggested,
                estimated_cost_cents=(
                    suggested * stock.last_unit_cost_cents
                    if stock.last_unit_cost_cents is not None
                    else None
                ),
            )
        )
    return sorted(
        lines, key=lambda line: (line.days_of_cover is None, line.days_of_cover, line.code)
    )
