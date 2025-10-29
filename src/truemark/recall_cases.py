"""Recall cases opened from a finding's traceability impact.

A finding says which certificates are suspect; a case turns that
population into tracked obligations, one party row per affected
certificate (or completed job not yet certificated). Notification,
acknowledgement and return tracking live in recall_workflow.
"""

from datetime import date
from typing import NamedTuple

from truemark import records
from truemark.dates import parse_date
from truemark.errors import BlockedError, ConflictError
from truemark.recall_impact import impact
from truemark.store import Store
from truemark.validation import require_code

CASE_COLUMNS = (
    "id, code, finding_id, status, opened_by, opened_on, due_on,"
    " closed_by, closed_on, resolution"
)
PARTY_COLUMNS = (
    "id, case_id, customer_code, instrument_code, job_code, certificate_number,"
    " notified_on, notified_by, channel, acknowledged_on, acknowledged_by,"
    " return_status, returned_on, recalibrated_on, disposition_note"
)


class RecallCase(NamedTuple):
    id: int
    code: str
    finding_id: int
    status: str
    opened_by: str
    opened_on: date
    due_on: date
    closed_by: str
    closed_on: date | None
    resolution: str


class RecallParty(NamedTuple):
    id: int
    case_id: int
    customer_code: str
    instrument_code: str
    job_code: str
    certificate_number: str
    notified_on: date | None
    notified_by: str
    channel: str
    acknowledged_on: date | None
    acknowledged_by: str
    return_status: str
    returned_on: date | None
    recalibrated_on: date | None
    disposition_note: str

    @property
    def resolved(self) -> bool:
        """Notified, acknowledged, and return dispositioned."""
        done = ("recalibrated", "waived", "not_required")
        return bool(self.notified_on and self.acknowledged_on and self.return_status in done)


def open_case(
    store: Store, *, actor: str, code: str, finding_id: int, opened_on: str, due_on: str
) -> RecallCase:
    """Snapshot the finding's affected population into party rows.

    Later impact changes do not silently grow the case, and a second
    open case for the same finding is refused so obligations are
    never split across two registers.
    """
    cleaned = require_code("code", code)
    opened, due = parse_date("opened_on", opened_on), parse_date("due_on", due_on)
    report = impact(store, finding_id)
    if due < opened:
        raise BlockedError(f"due_on {due} is before opened_on {opened}")
    if opened < report.finding.found_on:
        raise BlockedError(f"opened_on {opened} is before finding found_on "
                           f"{report.finding.found_on}")
    parties = [(c.customer_code, c.instrument_code, c.job_code, c.number)
               for c in report.certificates]
    certificated = {c.job_code for c in report.certificates}
    parties += [(j.customer_code, j.instrument_code, j.job_code, "")
                for j in report.jobs
                if j.job_code not in certificated and j.status == "completed"]
    if not parties:
        raise BlockedError(f"finding {report.finding.code} affects no certificates "
                           "or completed jobs; nothing to recall")
    with store.mutation(actor) as actor:
        existing = store.query_one(
            "SELECT code FROM recall_cases WHERE finding_id = ? AND status = 'open'",
            (finding_id,),
        )
        if existing is not None:
            raise ConflictError(f"finding {report.finding.code} already has open "
                                f"recall case {existing[0]}")
        case_id = records.create_coded(
            store, actor, "recall_cases", "recall case", "recall_case", cleaned,
            {"finding_id": finding_id, "opened_by": actor,
             "opened_on": opened.isoformat(), "due_on": due.isoformat()},
        )
        for customer, instrument, job, certificate in parties:
            records.insert_fields(store, "recall_parties", {
                "case_id": case_id, "customer_code": customer,
                "instrument_code": instrument, "job_code": job,
                "certificate_number": certificate})
        records.audit_change(store, actor, "recall_case.open", "recall_case", case_id,
                             f"{cleaned}:{report.finding.code}:parties={len(parties)}")
    return get_case(store, case_id)


def get_case(store: Store, case_id: int) -> RecallCase:
    return records.get_record(store, RecallCase, "recall_cases", CASE_COLUMNS,
                              case_id, "recall case")


def list_cases(store: Store, *, status: str | None = None,
               finding_id: int | None = None) -> list[RecallCase]:
    records.validate_status("recall case", status, ("open", "closed"))
    return records.list_filtered(store, RecallCase, "recall_cases", CASE_COLUMNS,
                                 [("status", status), ("finding_id", finding_id)],
                                 "due_on, code")


def list_parties(store: Store, case_id: int) -> list[RecallParty]:
    get_case(store, case_id)
    return records.list_records(
        store, RecallParty,
        f"SELECT {PARTY_COLUMNS} FROM recall_parties WHERE case_id = ?"
        " ORDER BY customer_code, job_code, certificate_number", (case_id,))


def get_party(store: Store, party_id: int) -> RecallParty:
    return records.get_record(store, RecallParty, "recall_parties", PARTY_COLUMNS,
                              party_id, "recall party")
