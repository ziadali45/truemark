"""Complaint analytics: pace, owners and repeat customers.

The workflow moves one complaint; analytics judges the
handling system. Response pace reads acknowledgement and
answer times against the deadline promised at receipt,
owner load names who carries the open queue, and repeat
customers separate one bad week from a relationship that
keeps generating complaints.

Verdicts here are deliberately blunt. A severity whose
answers miss the promised deadline half the time is not
unlucky, it is understaffed; an owner carrying five open
complaints is a queue, not a person; and a customer who
complains about the same category four times is reporting
a process, however politely each complaint was closed.
"""

from statistics import median
from typing import NamedTuple

from truemark.complaints import SEVERITIES, Complaint
from truemark.complaints_workflow import list_complaints
from truemark.dates import parse_date
from truemark.errors import ValidationError
from truemark.store import Store

OPEN_STATUSES = ("received", "acknowledged", "investigating", "responded")


def _all(store: Store) -> list[Complaint]:
    return list_complaints(store, limit=None)


class ResponsePace(NamedTuple):
    severity: str
    complaints: int
    acknowledged: int
    median_ack_days: float | None
    responded: int
    median_response_days: float | None
    on_time_pct: float | None
    verdict: str


def response_pace(store: Store) -> list[ResponsePace]:
    """Acknowledgement and response pace per severity.

    Deadlines differ by severity, so pace must too: a minor
    complaint answered in nine days kept its promise, a
    critical one answered in nine broke it twice over.
    On-time reads responded complaints against the stored
    due date, never against today's policy.
    """
    complaints = _all(store)
    rows: list[ResponsePace] = []
    for severity in SEVERITIES:
        mine = [c for c in complaints if c.severity == severity]
        ack_days = [
            (c.acknowledged_on - c.received_on).days for c in mine if c.acknowledged_on is not None
        ]
        answered = [c for c in mine if c.responded_on is not None]
        response_days = [
            (c.responded_on - c.received_on).days for c in answered if c.responded_on is not None
        ]
        on_time = sum(
            1
            for c in answered
            if c.responded_on is not None
            and c.response_due_on is not None
            and c.responded_on <= c.response_due_on
        )
        pct = round(100.0 * on_time / len(answered), 1) if answered else None
        if not mine:
            verdict = "no complaints at this severity"
        elif pct is not None and pct < 50:
            verdict = "deadline routinely missed"
        elif ack_days and median(ack_days) > 2:
            verdict = "acknowledgement too slow"
        elif pct is not None and pct >= 90:
            verdict = "promise kept"
        else:
            verdict = "watch the tail"
        rows.append(
            ResponsePace(
                severity=severity,
                complaints=len(mine),
                acknowledged=len(ack_days),
                median_ack_days=float(median(ack_days)) if ack_days else None,
                responded=len(answered),
                median_response_days=float(median(response_days)) if response_days else None,
                on_time_pct=pct,
                verdict=verdict,
            )
        )
    return rows


class ComplaintOwnerLoad(NamedTuple):
    owner: str
    open_complaints: int
    overdue_responses: int
    critical_open: int
    closed: int
    median_close_days: float | None
    risk: str


def owner_load(store: Store, *, as_of: str) -> list[ComplaintOwnerLoad]:
    """Open queue and track record per complaint owner.

    Unowned complaints group under "(unassigned)" rather
    than vanishing: an unowned critical complaint past its
    response date is the first row management should see.
    """
    day = parse_date("as_of", as_of)
    by_owner: dict[str, list[Complaint]] = {}
    for complaint in _all(store):
        by_owner.setdefault(complaint.owner or "(unassigned)", []).append(complaint)
    rows: list[ComplaintOwnerLoad] = []
    for owner, mine in by_owner.items():
        open_rows = [c for c in mine if c.status in OPEN_STATUSES]
        overdue = sum(
            1
            for c in open_rows
            if c.responded_on is None and c.response_due_on is not None and c.response_due_on < day
        )
        critical = sum(1 for c in open_rows if c.severity == "critical")
        close_days = [
            (c.closed_on - c.received_on).days
            for c in mine
            if c.status == "closed" and c.closed_on is not None
        ]
        if owner == "(unassigned)" and open_rows:
            risk = "nobody owns these"
        elif overdue and critical:
            risk = "critical and overdue"
        elif overdue:
            risk = "responses overdue"
        elif len(open_rows) >= 5:
            risk = "queue concentrated"
        else:
            risk = "steady"
        rows.append(
            ComplaintOwnerLoad(
                owner=owner,
                open_complaints=len(open_rows),
                overdue_responses=overdue,
                critical_open=critical,
                closed=sum(1 for c in mine if c.status == "closed"),
                median_close_days=float(median(close_days)) if close_days else None,
                risk=risk,
            )
        )
    rank = {"nobody owns these": 0, "critical and overdue": 1, "responses overdue": 2}
    return sorted(rows, key=lambda row: (rank.get(row.risk, 3), -row.open_complaints, row.owner))


class RepeatCustomer(NamedTuple):
    customer_id: int
    complaints: int
    open_complaints: int
    critical: int
    categories: str
    latest_on: str
    verdict: str


def repeat_customers(store: Store, *, minimum: int = 2) -> list[RepeatCustomer]:
    """Customers who complained more than once.

    One complaint is an incident; the third from the same
    customer is a pattern with a name on it. Categories are
    listed so a repeat across different failures reads
    differently from the same failure three times.
    """
    if minimum < 2 or minimum > 50:
        raise ValidationError("minimum must be between 2 and 50")
    by_customer: dict[int, list[Complaint]] = {}
    for complaint in _all(store):
        by_customer.setdefault(complaint.customer_id, []).append(complaint)
    rows: list[RepeatCustomer] = []
    for customer_id, mine in by_customer.items():
        if len(mine) < minimum:
            continue
        categories = sorted({c.category for c in mine})
        critical = sum(1 for c in mine if c.severity == "critical")
        if critical:
            verdict = "repeat with critical history"
        elif len(categories) == 1:
            verdict = "same failure repeatedly"
        elif len(mine) >= 4:
            verdict = "relationship at risk"
        else:
            verdict = "repeat customer"
        rows.append(
            RepeatCustomer(
                customer_id=customer_id,
                complaints=len(mine),
                open_complaints=sum(1 for c in mine if c.status in OPEN_STATUSES),
                critical=critical,
                categories=", ".join(categories),
                latest_on=max(c.received_on for c in mine).isoformat(),
                verdict=verdict,
            )
        )
    return sorted(rows, key=lambda row: (-row.complaints, row.customer_id))


class ChannelMix(NamedTuple):
    channel: str
    complaints: int
    share_pct: float | None
    critical: int
    median_response_days: float | None
    verdict: str


def channel_mix(store: Store) -> list[ChannelMix]:
    """Where complaints arrive, and whether channel predicts pace.

    Audit-raised complaints carry different weight from
    portal ones, and a channel whose complaints wait longest
    for an answer is usually the one nobody monitors.
    """
    complaints = _all(store)
    channels = sorted({c.channel for c in complaints})
    rows: list[ChannelMix] = []
    for channel in channels:
        mine = [c for c in complaints if c.channel == channel]
        pace = [(c.responded_on - c.received_on).days for c in mine if c.responded_on is not None]
        median_pace = float(median(pace)) if pace else None
        if channel == "audit" and mine:
            verdict = "assessor-visible, handle first"
        elif median_pace is not None and median_pace >= 7:
            verdict = "slowest answers arrive here"
        elif len(mine) * 2 > len(complaints):
            verdict = "dominant channel"
        else:
            verdict = "ordinary mix"
        rows.append(
            ChannelMix(
                channel=channel,
                complaints=len(mine),
                share_pct=round(100.0 * len(mine) / len(complaints), 1) if complaints else None,
                critical=sum(1 for c in mine if c.severity == "critical"),
                median_response_days=median_pace,
                verdict=verdict,
            )
        )
    return sorted(rows, key=lambda row: (-row.complaints, row.channel))


class SatisfactionProfile(NamedTuple):
    category: str
    closed: int
    scored: int
    mean_satisfaction: float | None
    low_scores: int
    verdict: str


def satisfaction_profile(store: Store) -> list[SatisfactionProfile]:
    """Closure satisfaction per complaint category.

    A category closed fast but scored poorly was answered,
    not resolved. Unscored closures are counted beside the
    mean so a flattering average over two scores cannot
    hide forty closures nobody asked about.
    """
    complaints = _all(store)
    rows: list[SatisfactionProfile] = []
    for category in sorted({c.category for c in complaints}):
        closed = [c for c in complaints if c.category == category and c.status == "closed"]
        scores = [c.satisfaction for c in closed if c.satisfaction is not None]
        mean = round(sum(scores) / len(scores), 2) if scores else None
        low = sum(1 for score in scores if score <= 2)
        if closed and not scores:
            verdict = "closed without asking"
        elif mean is not None and mean < 3:
            verdict = "answered, not resolved"
        elif low:
            verdict = "some customers left unhappy"
        elif mean is not None:
            verdict = "closures land well"
        else:
            verdict = "nothing closed yet"
        rows.append(
            SatisfactionProfile(
                category=category,
                closed=len(closed),
                scored=len(scores),
                mean_satisfaction=mean,
                low_scores=low,
                verdict=verdict,
            )
        )
    return sorted(rows, key=lambda row: (row.mean_satisfaction is None, row.mean_satisfaction or 0))


class BreachRow(NamedTuple):
    code: str
    severity: str
    owner: str
    response_due_on: str
    days_left: int
    status: str
    action: str


def breach_queue(store: Store, *, as_of: str, within_days: int = 3) -> list[BreachRow]:
    """Open complaints whose response deadline is near or past.

    Ageing lists everything open; the breach queue is the
    short list that changes today. Unacknowledged rows
    outrank acknowledged ones at the same deadline,
    because the customer has not even heard back.
    """
    if within_days < 0 or within_days > 30:
        raise ValidationError("within_days must be between 0 and 30")
    day = parse_date("as_of", as_of)
    rows: list[BreachRow] = []
    for complaint in _all(store):
        if complaint.status not in OPEN_STATUSES or complaint.responded_on is not None:
            continue
        if complaint.response_due_on is None:
            continue
        days_left = (complaint.response_due_on - day).days
        if days_left > within_days:
            continue
        if complaint.acknowledged_on is None:
            action = "acknowledge today"
        elif days_left < 0:
            action = "respond and apologise for delay"
        elif days_left == 0:
            action = "respond today"
        else:
            action = "draft the response now"
        rows.append(
            BreachRow(
                code=complaint.code,
                severity=complaint.severity,
                owner=complaint.owner or "(unassigned)",
                response_due_on=complaint.response_due_on.isoformat(),
                days_left=days_left,
                status=complaint.status,
                action=action,
            )
        )
    return sorted(rows, key=lambda row: (row.days_left, row.code))


class CategoryPace(NamedTuple):
    category: str
    complaints: int
    open_complaints: int
    median_close_days: float | None
    critical: int
    verdict: str


def category_pace(store: Store) -> list[CategoryPace]:
    """Complaint volume and closure pace per category.

    Turnaround complaints that close slowly while billing
    closes fast point at operations, not at the complaints
    desk. Critical count rides along so a small category
    with severe cases is not averaged away.
    """
    grouped: dict[str, list[Complaint]] = {}
    for complaint in _all(store):
        grouped.setdefault(complaint.category, []).append(complaint)
    rows: list[CategoryPace] = []
    for category, mine in grouped.items():
        close_days = [
            (c.closed_on - c.received_on).days
            for c in mine
            if c.status == "closed" and c.closed_on is not None
        ]
        median_close = float(median(close_days)) if close_days else None
        critical = sum(1 for c in mine if c.severity == "critical")
        if critical and len(mine) <= 3:
            verdict = "small category, severe cases"
        elif median_close is not None and median_close > 30:
            verdict = "closes slowly"
        elif not close_days and mine:
            verdict = "nothing closed yet"
        else:
            verdict = "ordinary pace"
        rows.append(
            CategoryPace(
                category=category,
                complaints=len(mine),
                open_complaints=sum(1 for c in mine if c.status in OPEN_STATUSES),
                median_close_days=median_close,
                critical=critical,
                verdict=verdict,
            )
        )
    return sorted(rows, key=lambda row: (-row.complaints, row.category))
