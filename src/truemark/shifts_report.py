"""Shift handover reports: unacknowledged, overdue and summary.

A handover nobody acknowledged is a gap in the chain of custody:
the incoming lead never confirmed they saw the open items. The
overdue report therefore lists open handovers whose shift date
has passed (plus acknowledged ones still carrying critical items
past their shift), oldest first, so the lab manager can chase
the acknowledgement rather than discover the gap at audit.
"""

from datetime import date
from typing import NamedTuple

from truemark.dates import parse_date
from truemark.store import Store


class OverdueHandover(NamedTuple):
    id: int
    code: str
    branch_code: str
    shift_date: date
    shift_kind: str
    outgoing_lead: str
    incoming_lead: str
    status: str
    days_overdue: int
    open_items: int
    critical_items: int


def overdue_handovers(store: Store, *, as_of: str) -> list[OverdueHandover]:
    """Unacknowledged past shifts, and acknowledged critical carry."""
    day = parse_date("as_of", as_of)
    rows = store.query_all(
        "SELECT h.id, h.code, b.code AS branch_code, h.shift_date, h.shift_kind,"
        " h.outgoing_lead, h.incoming_lead, h.status,"
        " SUM(i.status = 'open') AS open_items,"
        " SUM(i.status = 'open' AND i.priority = 'critical') AS critical_items"
        " FROM shift_handovers h JOIN branches b ON b.id = h.branch_id"
        " LEFT JOIN handover_items i ON i.handover_id = h.id"
        " WHERE h.shift_date < ? AND h.status != 'closed'"
        " GROUP BY h.id"
        " HAVING h.status = 'open' OR critical_items > 0"
        " ORDER BY h.shift_date, h.id",
        (day.isoformat(),),
    )
    result = []
    for row in rows:
        shift_day = date.fromisoformat(str(row["shift_date"]))
        result.append(
            OverdueHandover(
                id=int(row["id"]),
                code=str(row["code"]),
                branch_code=str(row["branch_code"]),
                shift_date=shift_day,
                shift_kind=str(row["shift_kind"]),
                outgoing_lead=str(row["outgoing_lead"]),
                incoming_lead=str(row["incoming_lead"]),
                status=str(row["status"]),
                days_overdue=(day - shift_day).days,
                open_items=int(row["open_items"] or 0),
                critical_items=int(row["critical_items"] or 0),
            )
        )
    return result


class HandoverSummary(NamedTuple):
    branch_code: str
    handovers: int
    unacknowledged: int
    acknowledged: int
    closed: int
    open_items: int
    carried_items: int
    resolved_items: int


def handover_summary(store: Store) -> list[HandoverSummary]:
    """Per-branch handover and item counts for management review."""
    rows = store.query_all(
        "SELECT b.code AS branch_code, COUNT(DISTINCT h.id) AS handovers,"
        " COUNT(DISTINCT CASE WHEN h.status = 'open' THEN h.id END) AS unack,"
        " COUNT(DISTINCT CASE WHEN h.status = 'acknowledged' THEN h.id END) AS ack,"
        " COUNT(DISTINCT CASE WHEN h.status = 'closed' THEN h.id END) AS closed,"
        " SUM(i.status = 'open') AS open_items,"
        " SUM(i.status = 'carried') AS carried_items,"
        " SUM(i.status = 'resolved') AS resolved_items"
        " FROM branches b LEFT JOIN shift_handovers h ON h.branch_id = b.id"
        " LEFT JOIN handover_items i ON i.handover_id = h.id"
        " GROUP BY b.id HAVING handovers > 0 ORDER BY b.code"
    )
    return [
        HandoverSummary(
            branch_code=str(row["branch_code"]),
            handovers=int(row["handovers"]),
            unacknowledged=int(row["unack"]),
            acknowledged=int(row["ack"]),
            closed=int(row["closed"]),
            open_items=int(row["open_items"] or 0),
            carried_items=int(row["carried_items"] or 0),
            resolved_items=int(row["resolved_items"] or 0),
        )
        for row in rows
    ]
