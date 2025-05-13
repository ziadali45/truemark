"""Customer complaints handling workflow.

A complaint is acknowledged, investigated, answered and closed
with root cause and corrective action recorded — the ISO 17025
expectation that complaints are handled, not just noted. Each
transition writes an event, response deadlines are explicit,
and closing without a response and root cause is refused.

Response deadlines run from receipt and depend on severity:
critical complaints about a result that may have left the
laboratory get two days, major complaints five, minor ten.
The deadline is stored on the complaint itself, so changing
the policy later never rewrites what a customer was promised.
Acknowledgement is a separate step from investigation because
the customer should hear that the complaint landed before the
laboratory knows whether it is justified. Rejection is kept
distinct from closure: a rejected complaint was assessed as
not substantiated, while a closed one was answered and its
corrective action, if any, is part of the quality record.
"""

from datetime import date, timedelta
from typing import NamedTuple

from truemark import records
from truemark.customers import get_customer
from truemark.dates import parse_date
from truemark.store import Store
from truemark.validation import optional_text, require_choice, require_code, require_text

CHANNELS = ("email", "phone", "letter", "audit", "portal")
CATEGORIES = ("result", "turnaround", "certificate", "billing", "communication", "other")
SEVERITIES = ("minor", "major", "critical")
STATUSES = ("received", "acknowledged", "investigating", "responded", "closed", "rejected")
RESPONSE_DAYS = {"critical": 2, "major": 5, "minor": 10}


class Complaint(NamedTuple):
    id: int
    code: str
    customer_id: int
    job_id: int | None
    certificate_id: int | None
    received_on: date
    channel: str
    category: str
    severity: str
    description: str
    status: str
    owner: str
    acknowledged_on: date | None
    response_due_on: date | None
    responded_on: date | None
    response: str
    root_cause: str
    corrective_action: str
    closed_on: date | None
    satisfaction: int | None


COMPLAINT_COLUMNS = (
    "id, code, customer_id, job_id, certificate_id, received_on, channel, category, "
    "severity, description, status, owner, acknowledged_on, response_due_on, "
    "responded_on, response, root_cause, corrective_action, closed_on, satisfaction"
)


def record_complaint_event(
    store: Store, *, complaint_id: int, kind: str, on: date, actor: str, note: str = ""
) -> None:
    fields = {"complaint_id": complaint_id, "kind": kind, "occurred_on": on.isoformat()}
    fields.update({"recorded_by": actor, "note": note})
    records.insert_fields(store, "complaint_events", fields)


def get_complaint(store: Store, complaint_id: int) -> Complaint:
    return records.get_record(
        store, Complaint, "complaints", COMPLAINT_COLUMNS, complaint_id, "complaint"
    )


def receive_complaint(
    store: Store,
    *,
    actor: str,
    code: str,
    customer_id: int,
    received_on: str,
    channel: str,
    category: str,
    description: str,
    severity: str = "minor",
    job_id: int | None = None,
    certificate_id: int | None = None,
    owner: str | None = None,
) -> Complaint:
    cleaned = require_code("code", code)
    require_choice("channel", channel, CHANNELS)
    require_choice("category", category, CATEGORIES)
    require_choice("severity", severity, SEVERITIES)
    day = parse_date("received_on", received_on)
    due = day + timedelta(days=RESPONSE_DAYS[severity])
    with store.mutation(actor) as actor:
        get_customer(store, customer_id)
        fields = {
            "customer_id": customer_id,
            "job_id": job_id,
            "certificate_id": certificate_id,
            "received_on": day.isoformat(),
            "channel": channel,
            "category": category,
            "severity": severity,
            "description": require_text("description", description, max_length=1000),
            "owner": optional_text("owner", owner, max_length=100),
            "response_due_on": due.isoformat(),
        }
        complaint_id = records.create_coded(
            store, actor, "complaints", "complaint", "complaint", cleaned, fields
        )
        record_complaint_event(
            store, complaint_id=complaint_id, kind="received", on=day, actor=actor
        )
    return get_complaint(store, complaint_id)


class ComplaintAgeing(NamedTuple):
    complaint_code: str
    severity: str
    status: str
    received_on: date
    response_due_on: date | None
    age_days: int
    days_overdue: int
    owner: str


def complaint_ageing(store: Store, *, as_of: date) -> list[ComplaintAgeing]:
    """Open complaints ordered by how far past response deadline they are."""
    rows = records.list_records(
        store,
        Complaint,
        f"SELECT {COMPLAINT_COLUMNS} FROM complaints"
        " WHERE status NOT IN ('closed', 'rejected') ORDER BY response_due_on, code",
    )
    ageing = []
    for complaint in rows:
        due = complaint.response_due_on
        overdue = max(0, (as_of - due).days) if due is not None else 0
        ageing.append(
            ComplaintAgeing(
                complaint_code=complaint.code,
                severity=complaint.severity,
                status=complaint.status,
                received_on=complaint.received_on,
                response_due_on=due,
                age_days=max(0, (as_of - complaint.received_on).days),
                days_overdue=overdue,
                owner=complaint.owner,
            )
        )
    return sorted(ageing, key=lambda item: (-item.days_overdue, item.complaint_code))


def complaint_summary(store: Store, *, since: date, until: date) -> dict[str, object]:
    """Management-review summary of complaints received in a period.

    Response-time figures use only answered complaints, so an open
    backlog cannot flatter the average.
    """
    rows = records.list_records(
        store,
        Complaint,
        f"SELECT {COMPLAINT_COLUMNS} FROM complaints"
        " WHERE received_on BETWEEN ? AND ? ORDER BY received_on, code",
        (since.isoformat(), until.isoformat()),
    )
    by_category: dict[str, int] = {}
    by_severity: dict[str, int] = {}
    by_status: dict[str, int] = {}
    response_days: list[int] = []
    scores: list[int] = []
    for complaint in rows:
        by_category[complaint.category] = by_category.get(complaint.category, 0) + 1
        by_severity[complaint.severity] = by_severity.get(complaint.severity, 0) + 1
        by_status[complaint.status] = by_status.get(complaint.status, 0) + 1
        if complaint.responded_on is not None:
            response_days.append((complaint.responded_on - complaint.received_on).days)
        if complaint.satisfaction is not None:
            scores.append(complaint.satisfaction)
    answered = len(response_days)
    return {
        "since": since,
        "until": until,
        "received": len(rows),
        "by_category": by_category,
        "by_severity": by_severity,
        "by_status": by_status,
        "answered": answered,
        "average_response_days": round(sum(response_days) / answered, 2) if answered else None,
        "worst_response_days": max(response_days) if answered else None,
        "average_satisfaction": round(sum(scores) / len(scores), 2) if scores else None,
        "open_critical": sum(
            1
            for complaint in rows
            if complaint.severity == "critical" and complaint.status not in ("closed", "rejected")
        ),
    }
