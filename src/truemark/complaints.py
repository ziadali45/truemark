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

from datetime import date
from typing import NamedTuple

from truemark import records
from truemark.store import Store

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
