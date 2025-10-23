"""Archive index search and restore drills.

An archive nobody has tried to restore is a hope, not a backup.
Drills run against completed batches and record duration, records
checked, checksum verification and failures; a drill passes only
when checksums verified and nothing failed. Search spans every
batch by code, record type, note or assessor.
"""

from datetime import date
from typing import NamedTuple

from truemark import records
from truemark.archive_batches import BATCH_COLUMNS, ArchiveBatch, get_batch
from truemark.dates import parse_date
from truemark.errors import BlockedError, ConflictError, ValidationError
from truemark.store import Store
from truemark.validation import optional_text, require_code, require_text

BATCH_STATUSES = ("assessed", "approved", "completed", "rejected")
DRILL_STATUSES = ("scheduled", "passed", "failed", "cancelled")


def search_archive(
    store: Store,
    *,
    query: str | None = None,
    status: str | None = None,
    record_type: str | None = None,
    limit: int | None = None,
    offset: int = 0,
) -> list[ArchiveBatch]:
    """Find batches by text in code, record type, note or assessor."""
    records.validate_status("archive batch", status, BATCH_STATUSES)
    clauses: list[str] = []
    params: list[object] = []
    if query is not None and query.strip():
        escaped = query.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        pattern = f"%{escaped}%"
        fields = ("code", "record_type", "note", "assessed_by", "approved_by")
        clauses.append("(" + " OR ".join(f"{field} LIKE ? ESCAPE '\\'" for field in fields) + ")")
        params.extend([pattern] * len(fields))
    if status is not None:
        clauses.append("status = ?")
        params.append(status)
    if record_type is not None:
        clauses.append("record_type = ?")
        params.append(require_text("record_type", record_type, max_length=64))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    sql = f"SELECT {BATCH_COLUMNS} FROM archive_batches{where} ORDER BY as_of DESC, code"
    return records.list_page(store, ArchiveBatch, sql, params, page=(limit, offset))


class RestoreDrill(NamedTuple):
    id: int
    code: str
    batch_id: int
    scope: str
    status: str
    scheduled_on: date
    due_on: date
    scheduled_by: str
    performed_by: str = ""
    performed_on: date | None = None
    duration_minutes: int | None = None
    records_checked: int | None = None
    checksum_verified: bool | None = None
    failures: int | None = None
    failure_detail: str = ""
    note: str = ""


_DRILL_COLUMNS = (
    "id, code, batch_id, scope, status, scheduled_on, due_on, scheduled_by,"
    " performed_by, performed_on, duration_minutes, records_checked,"
    " checksum_verified, failures, failure_detail, note"
)


def get_drill(store: Store, drill_id: int) -> RestoreDrill:
    table = "archive_restore_drills"
    return records.get_record(store, RestoreDrill, table, _DRILL_COLUMNS, drill_id, "restore drill")


def schedule_drill(
    store: Store,
    *,
    actor: str,
    code: str,
    batch_id: int,
    scope: str,
    scheduled_on: str,
    due_on: str,
    note: str | None = None,
) -> RestoreDrill:
    cleaned = require_code("code", code)
    scheduled = parse_date("scheduled_on", scheduled_on)
    due = parse_date("due_on", due_on)
    if due < scheduled:
        raise ValidationError("due_on is before scheduled_on")
    with store.mutation(actor) as actor:
        batch = get_batch(store, batch_id)
        if batch.status != "completed":
            raise BlockedError(
                f"archive batch {batch.code} is {batch.status}; drills need a completed batch"
            )
        open_drill = store.query_one(
            "SELECT id FROM archive_restore_drills WHERE batch_id = ? AND status = 'scheduled'",
            (batch_id,),
        )
        if open_drill is not None:
            raise ConflictError(f"batch {batch.code} already has a scheduled drill")
        drill_id = records.create_coded(
            store,
            actor,
            "archive_restore_drills",
            "restore drill",
            "archive_drill",
            cleaned,
            {
                "batch_id": batch_id,
                "scope": require_text("scope", scope, max_length=300),
                "scheduled_on": scheduled.isoformat(),
                "due_on": due.isoformat(),
                "scheduled_by": actor,
                "note": optional_text("note", note),
            },
            audit_action="archive.drill_schedule",
            audit_entity=("archive_batch", batch_id),
            audit_detail=f"{cleaned} for {batch.code}",
        )
    return get_drill(store, drill_id)
