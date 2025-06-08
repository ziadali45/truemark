"""Archive batch assessment under retention policy and legal hold.

A batch is an assessed, approved plan to archive records of one
type past their retention cutoff. Assessment counts eligible
records and subtracts those protected by an active legal hold.
Approval is a separate act from assessment, and completion
records how many records were actually archived. Nothing here
deletes records; archival itself stays external. The assessed
counts are frozen on the batch so the approver sees exactly
what was assessed. Customer-scoped holds only subtract
records whose type carries a customer link.
"""

from datetime import date
from typing import NamedTuple

from truemark import records
from truemark.dates import parse_date
from truemark.errors import ValidationError
from truemark.retention import QUERIES, retention_cutoff
from truemark.retention_policy import policy_years
from truemark.store import Store
from truemark.validation import optional_text, require_code

# Record types whose rows carry a customer link a hold can target.
_CUSTOMER_LINK = {
    "calibration_jobs": "JOIN instruments i ON i.id = t.instrument_id",
    "certificates": "JOIN calibration_jobs j ON j.id = t.job_id"
    " JOIN instruments i ON i.id = j.instrument_id",
    "invoices": "",
}
_CUSTOMER_COLUMN = {
    "calibration_jobs": "i.customer_id",
    "certificates": "i.customer_id",
    "invoices": "t.customer_id",
}


class ArchiveBatch(NamedTuple):
    id: int
    code: str
    record_type: str
    as_of: date
    retention_years: int
    eligible: int
    held: int
    archived: int
    status: str
    assessed_by: str
    approved_by: str
    completed_on: date | None
    note: str


BATCH_COLUMNS = (
    "id, code, record_type, as_of, retention_years, eligible, held, archived, "
    "status, assessed_by, approved_by, completed_on, note"
)


def _query_for(record_type: str) -> tuple[str, str]:
    for table, date_column, condition in QUERIES:
        if table == record_type:
            return date_column, condition
    raise ValidationError(f"unknown record type: {record_type}")


def _counts(store: Store, record_type: str, cutoff: date) -> tuple[int, int]:
    """Eligible records past cutoff, and how many an active hold protects."""
    date_column, condition = _query_for(record_type)
    condition = condition.replace("status", "t.status", 1)
    join = _CUSTOMER_LINK.get(record_type)
    customer_clause = ""
    if join is not None:
        customer_clause = (
            f" OR (h.customer_id IS NOT NULL AND h.customer_id = {_CUSTOMER_COLUMN[record_type]})"
        )
    row = records.require_row(
        store,
        f"SELECT COUNT(*) AS eligible,"
        f" SUM(CASE WHEN EXISTS (SELECT 1 FROM legal_holds h"
        f" WHERE h.record_type = ? AND h.status = 'active'"
        f" AND (h.record_id = t.id"
        f" OR (h.record_id IS NULL AND h.customer_id IS NULL){customer_clause}))"
        f" THEN 1 ELSE 0 END) AS held"
        f" FROM {record_type} t {join or ''}"
        f" WHERE {condition} AND t.{date_column} IS NOT NULL AND t.{date_column} < ?",
        (record_type, cutoff.isoformat()),
        "archive assessment query returned no row",
    )
    return int(row["eligible"]), int(row["held"] or 0)


def assess_archive(
    store: Store,
    *,
    actor: str,
    code: str,
    record_type: str,
    as_of: str,
    retention_years: int | None = None,
    note: str | None = None,
) -> ArchiveBatch:
    cleaned = require_code("code", code)
    day = parse_date("as_of", as_of)
    years = retention_years if retention_years is not None else policy_years(store, record_type)
    cutoff = retention_cutoff(as_of=as_of, retention_years=years)
    with store.mutation(actor) as actor:
        eligible, held = _counts(store, record_type, cutoff)
        batch_id = records.create_coded(
            store,
            actor,
            "archive_batches",
            "archive batch",
            "archive_batch",
            cleaned,
            {
                "record_type": record_type,
                "as_of": day.isoformat(),
                "retention_years": years,
                "eligible": eligible,
                "held": held,
                "assessed_by": actor,
                "note": optional_text("note", note),
            },
            audit_action="archive.assess",
        )
    return get_batch(store, batch_id)


def get_batch(store: Store, batch_id: int) -> ArchiveBatch:
    return records.get_record(
        store, ArchiveBatch, "archive_batches", BATCH_COLUMNS, batch_id, "archive batch"
    )
