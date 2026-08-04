"""Credit analytics: hold duration, repeats and release behaviour.

A hold stops new work; analytics asks whether holds work.
Duration by source separates manual judgement from the
level-4 automatic stop, repeat holds name customers who
cycle in and out, and release behaviour shows whether
holds end because invoices were paid or because someone
forced the override.
"""

from statistics import median
from typing import NamedTuple

from truemark.credit_holds import HOLD_SOURCES, CreditHold
from truemark.dates import parse_date
from truemark.errors import ValidationError
from truemark.records import from_row
from truemark.store import Store

_COLUMNS = (
    "id, customer_id, invoice_id, source, status, reason,"
    " placed_by, placed_on, released_by, released_on, release_reason"
)


def _holds(store: Store) -> list[CreditHold]:
    rows = store.query_all(f"SELECT {_COLUMNS} FROM customer_credit_holds ORDER BY placed_on, id")
    return [from_row(CreditHold, row) for row in rows]


class HoldDuration(NamedTuple):
    source: str
    holds: int
    active: int
    released: int
    median_days_held: float | None
    longest_days_held: int | None
    verdict: str


def hold_duration(store: Store, *, as_of: str) -> list[HoldDuration]:
    """How long holds last, manual against level-4 automatic.

    Active holds count to the as-of day, so a forgotten
    manual hold grows in the statistics until someone
    releases it. That is deliberate: forgotten holds are
    exactly what this report exists to surface.
    """
    day = parse_date("as_of", as_of)
    holds = _holds(store)
    rows: list[HoldDuration] = []
    for source in HOLD_SOURCES:
        mine = [hold for hold in holds if hold.source == source]
        spans = [((hold.released_on or day) - hold.placed_on).days for hold in mine]
        active = sum(1 for hold in mine if hold.status == "active")
        if source == "manual" and spans and max(spans) > 180:
            verdict = "manual holds forgotten"
        elif mine and active == len(mine):
            verdict = "none ever released"
        elif spans and median(spans) > 90:
            verdict = "holds drag for quarters"
        elif mine:
            verdict = "holds resolve"
        else:
            verdict = "never used"
        rows.append(
            HoldDuration(
                source=source,
                holds=len(mine),
                active=active,
                released=len(mine) - active,
                median_days_held=float(median(spans)) if spans else None,
                longest_days_held=max(spans) if spans else None,
                verdict=verdict,
            )
        )
    return rows


class RepeatHold(NamedTuple):
    customer_id: int
    holds: int
    active_now: bool
    total_days_held: int
    sources: str
    latest_placed_on: str
    verdict: str


def repeat_holds(store: Store, *, as_of: str, minimum: int = 2) -> list[RepeatHold]:
    """Customers held more than once.

    One hold is an incident; a customer cycling through
    holds is a credit policy question. Total days held
    weighs the cycle, because three short holds and one
    year-long hold are different relationships.
    """
    if minimum < 2 or minimum > 50:
        raise ValidationError("minimum must be between 2 and 50")
    day = parse_date("as_of", as_of)
    grouped: dict[int, list[CreditHold]] = {}
    for hold in _holds(store):
        grouped.setdefault(hold.customer_id, []).append(hold)
    rows: list[RepeatHold] = []
    for customer_id, holds in grouped.items():
        if len(holds) < minimum:
            continue
        total_days = sum(((h.released_on or day) - h.placed_on).days for h in holds)
        active_now = any(hold.status == "active" for hold in holds)
        if active_now and len(holds) >= 3:
            verdict = "cycling and currently held"
        elif total_days > 365:
            verdict = "held most of a year in total"
        elif active_now:
            verdict = "repeat and currently held"
        else:
            verdict = "repeat customer"
        rows.append(
            RepeatHold(
                customer_id=customer_id,
                holds=len(holds),
                active_now=active_now,
                total_days_held=total_days,
                sources=", ".join(sorted({hold.source for hold in holds})),
                latest_placed_on=max(h.placed_on for h in holds).isoformat(),
                verdict=verdict,
            )
        )
    return sorted(rows, key=lambda row: (-row.holds, row.customer_id))
