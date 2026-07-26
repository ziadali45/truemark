"""Complaint analytics: pace, owners and repeat customers.

The workflow moves one complaint; analytics judges the
handling system. Response pace reads acknowledgement and
answer times against the deadline promised at receipt,
owner load names who carries the open queue, and repeat
customers separate one bad week from a relationship that
keeps generating complaints.
"""

from statistics import median
from typing import NamedTuple

from truemark.complaints import SEVERITIES, Complaint
from truemark.complaints_workflow import list_complaints
from truemark.dates import parse_date
from truemark.store import Store

OPEN_STATUSES = ("received", "acknowledged", "investigating", "responded")


def _all(store: Store) -> list[Complaint]:
    return list_complaints(store, limit=100000)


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
