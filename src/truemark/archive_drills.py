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


def list_drills(
    store: Store,
    *,
    batch_id: int | None = None,
    status: str | None = None,
    limit: int | None = None,
    offset: int = 0,
) -> list[RestoreDrill]:
    records.validate_status("restore drill", status, DRILL_STATUSES)
    if batch_id is not None:
        get_batch(store, batch_id)
    return records.list_filtered(
        store,
        RestoreDrill,
        "archive_restore_drills",
        _DRILL_COLUMNS,
        [("batch_id", batch_id), ("status", status)],
        "due_on, code",
        page=(limit, offset),
    )


def complete_drill(
    store: Store,
    *,
    actor: str,
    drill_id: int,
    performed_on: str,
    duration_minutes: int,
    records_checked: int,
    checksum_verified: bool,
    failures: int = 0,
    failure_detail: str | None = None,
) -> RestoreDrill:
    """Record a performed drill; the outcome is derived, not claimed."""
    performed = parse_date("performed_on", performed_on)
    if isinstance(duration_minutes, bool) or duration_minutes <= 0:
        raise ValidationError(f"duration_minutes must be positive, got {duration_minutes}")
    if isinstance(records_checked, bool) or records_checked < 0:
        raise ValidationError(f"records_checked must not be negative, got {records_checked}")
    if isinstance(failures, bool) or failures < 0:
        raise ValidationError(f"failures must not be negative, got {failures}")
    detail = optional_text("failure_detail", failure_detail, max_length=1000)
    if failures and not detail:
        raise ValidationError("failures need a failure_detail saying what broke")
    if not checksum_verified and not detail:
        raise ValidationError("an unverified checksum needs a failure_detail")
    passed = checksum_verified and failures == 0
    with store.mutation(actor) as actor:
        drill = get_drill(store, drill_id)
        records.require_status("restore drill", drill.code, drill.status, "scheduled")
        if performed < drill.scheduled_on:
            raise ValidationError("performed_on is before the drill was scheduled")
        records.update_fields(
            store,
            "archive_restore_drills",
            drill_id,
            {
                "status": "passed" if passed else "failed",
                "performed_by": actor,
                "performed_on": performed.isoformat(),
                "duration_minutes": duration_minutes,
                "records_checked": records_checked,
                "checksum_verified": 1 if checksum_verified else 0,
                "failures": failures,
                "failure_detail": detail,
            },
        )
        batch = get_batch(store, drill.batch_id)
        outcome = "passed" if passed else "failed"
        records.audit_change(
            store,
            actor,
            f"archive.drill_{outcome}",
            "archive_batch",
            drill.batch_id,
            f"{drill.code} for {batch.code}: {records_checked} checked, {failures} failures",
        )
    return get_drill(store, drill_id)


def cancel_drill(store: Store, *, actor: str, drill_id: int) -> RestoreDrill:
    with store.mutation(actor) as actor:
        drill = get_drill(store, drill_id)
        records.require_status("restore drill", drill.code, drill.status, "scheduled")
        records.update_fields(store, "archive_restore_drills", drill_id, {"status": "cancelled"})
        records.audit_change(
            store, actor, "archive.drill_cancel", "archive_batch", drill.batch_id, drill.code
        )
    return get_drill(store, drill_id)


class OverdueDrill(NamedTuple):
    code: str
    batch_code: str
    record_type: str
    scope: str
    due_on: date
    days_overdue: int


def overdue_drills(store: Store, *, as_of: str) -> list[OverdueDrill]:
    """Scheduled drills past due, longest-waiting first."""
    day = parse_date("as_of", as_of)
    rows = store.query_all(
        "SELECT d.code, b.code AS batch_code, b.record_type, d.scope, d.due_on"
        " FROM archive_restore_drills d JOIN archive_batches b ON b.id = d.batch_id"
        " WHERE d.status = 'scheduled' AND d.due_on < ? ORDER BY d.due_on, d.code",
        (day.isoformat(),),
    )
    result: list[OverdueDrill] = []
    for row in rows:
        due = date.fromisoformat(str(row["due_on"]))
        result.append(
            OverdueDrill(
                code=str(row["code"]),
                batch_code=str(row["batch_code"]),
                record_type=str(row["record_type"]),
                scope=str(row["scope"]),
                due_on=due,
                days_overdue=(day - due).days,
            )
        )
    return result


def drill_summary(store: Store) -> dict[str, object]:
    """Drill counts by outcome plus batches never yet drilled."""
    rows = store.query_all(
        "SELECT status, COUNT(*) AS drills FROM archive_restore_drills GROUP BY status"
    )
    by_status = {str(row["status"]): int(row["drills"]) for row in rows}
    undrilled = records.count_where(
        store,
        "SELECT COUNT(*) FROM archive_batches b WHERE b.status = 'completed'"
        " AND NOT EXISTS (SELECT 1 FROM archive_restore_drills d"
        " WHERE d.batch_id = b.id AND d.status IN ('passed', 'failed'))",
        (),
    )
    return {
        "drills_by_status": by_status,
        "total_drills": sum(by_status.values()),
        "completed_batches_never_drilled": undrilled,
    }
