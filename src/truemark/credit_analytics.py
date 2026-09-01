"""Credit analytics: hold duration, repeats and release behaviour.

A hold stops new work; analytics asks whether holds work.
Duration by source separates manual judgement from the
level-4 automatic stop, repeat holds name customers who
cycle in and out, and release behaviour shows whether
holds end because invoices were paid or because someone
forced the override.

Manual holds are judged more harshly than automatic ones
because a person chose them and a person must revisit
them. Repeat customers are measured on total days held,
not hold count alone, so three brief holds that were
paid promptly read differently from one hold that quietly
consumed most of a trading year.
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


class PlacerLoad(NamedTuple):
    placed_by: str
    holds_placed: int
    customers: int
    still_active: int
    median_days_held: float | None
    verdict: str


def placer_load(store: Store, *, as_of: str) -> list[PlacerLoad]:
    """Who places holds, and whether theirs get released.

    Holds are a strong lever; concentration in one person
    means credit judgement has a single point of failure,
    and holds that never release under one placer suggest
    the release conversation is not happening.
    """
    day = parse_date("as_of", as_of)
    grouped: dict[str, list[CreditHold]] = {}
    for hold in _holds(store):
        grouped.setdefault(hold.placed_by, []).append(hold)
    rows: list[PlacerLoad] = []
    total = sum(len(holds) for holds in grouped.values())
    for placer, holds in grouped.items():
        spans = [((h.released_on or day) - h.placed_on).days for h in holds]
        active = sum(1 for hold in holds if hold.status == "active")
        if total and len(holds) * 2 > total and len(grouped) > 1:
            verdict = "one judgement carries credit"
        elif active == len(holds) and len(holds) >= 3:
            verdict = "holds never released"
        elif spans and median(spans) > 180:
            verdict = "long holds under this placer"
        else:
            verdict = "ordinary load"
        rows.append(
            PlacerLoad(
                placed_by=placer,
                holds_placed=len(holds),
                customers=len({hold.customer_id for hold in holds}),
                still_active=active,
                median_days_held=float(median(spans)) if spans else None,
                verdict=verdict,
            )
        )
    return sorted(rows, key=lambda row: (-row.holds_placed, row.placed_by))


class ActiveHoldAge(NamedTuple):
    customer_id: int
    source: str
    placed_on: str
    age_days: int
    reason: str
    verdict: str


def active_hold_ageing(store: Store, *, as_of: str) -> list[ActiveHoldAge]:
    """Every active hold by age, oldest first.

    The active list is a work queue: oldest holds are
    either customers lost already or releases nobody
    processed. Reason rides along so the call starts
    informed.
    """
    day = parse_date("as_of", as_of)
    rows: list[ActiveHoldAge] = []
    for hold in _holds(store):
        if hold.status != "active":
            continue
        age = (day - hold.placed_on).days
        if age > 365:
            verdict = "held over a year"
        elif age > 180:
            verdict = "release conversation overdue"
        elif age > 90:
            verdict = "ageing hold"
        else:
            verdict = "recent hold"
        rows.append(
            ActiveHoldAge(
                customer_id=hold.customer_id,
                source=hold.source,
                placed_on=hold.placed_on.isoformat(),
                age_days=age,
                reason=hold.reason,
                verdict=verdict,
            )
        )
    return sorted(rows, key=lambda row: (-row.age_days, row.customer_id))


class ReleaseProfile(NamedTuple):
    released_by: str
    releases: int
    median_days_held: float | None
    quick_releases: int
    verdict: str


def release_profile(store: Store) -> list[ReleaseProfile]:
    """Who releases holds, and how quickly after placement.

    A hold released within days, repeatedly, was either
    placed in error or released under pressure; either
    pattern weakens the lever for everyone else.
    """
    grouped: dict[str, list[CreditHold]] = {}
    for hold in _holds(store):
        if hold.status == "released" and hold.released_on is not None:
            grouped.setdefault(hold.released_by or "(unrecorded)", []).append(hold)
    rows: list[ReleaseProfile] = []
    for releaser, holds in grouped.items():
        spans = [
            (hold.released_on - hold.placed_on).days
            for hold in holds
            if hold.released_on is not None
        ]
        quick = sum(1 for span in spans if span <= 7)
        if quick and quick * 2 >= len(holds) and len(holds) >= 2:
            verdict = "holds released within days"
        elif spans and median(spans) > 180:
            verdict = "releases only after quarters"
        else:
            verdict = "ordinary releases"
        rows.append(
            ReleaseProfile(
                released_by=releaser,
                releases=len(holds),
                median_days_held=float(median(spans)) if spans else None,
                quick_releases=quick,
                verdict=verdict,
            )
        )
    return sorted(rows, key=lambda row: (-row.releases, row.released_by))
