"""Archive batch approval, completion and listing."""

from truemark import records
from truemark.archive_batches import BATCH_COLUMNS, ArchiveBatch, get_batch
from truemark.dates import parse_date
from truemark.errors import BlockedError, ValidationError
from truemark.store import Store


def list_archive_batches(
    store: Store,
    *,
    status: str | None = None,
    limit: int | None = None,
    offset: int = 0,
) -> list[ArchiveBatch]:
    records.validate_status(
        "archive batch", status, ("assessed", "approved", "completed", "rejected")
    )
    return records.list_filtered(
        store,
        ArchiveBatch,
        "archive_batches",
        BATCH_COLUMNS,
        [("status", status)],
        "as_of DESC, code",
        page=(limit, offset),
    )


def _transition(
    store: Store,
    *,
    actor: str,
    batch_id: int,
    from_status: str,
    to_status: str,
    fields: dict[str, object],
) -> ArchiveBatch:
    with store.mutation(actor) as actor:
        batch = get_batch(store, batch_id)
        records.require_status("archive batch", batch.code, batch.status, from_status)
        records.update_fields(store, "archive_batches", batch_id, {"status": to_status, **fields})
        records.audit_change(
            store, actor, f"archive.{to_status}", "archive_batch", batch_id, batch.code
        )
    return get_batch(store, batch_id)


def approve_batch(store: Store, *, actor: str, batch_id: int) -> ArchiveBatch:
    """Approve an assessed batch; the assessor cannot approve their own.

    Separation between assessment and approval is the control that
    stops one person both choosing and authorising an archival.
    """
    batch = get_batch(store, batch_id)
    if actor == batch.assessed_by:
        raise BlockedError("the assessor cannot approve their own archive batch")
    return _transition(
        store,
        actor=actor,
        batch_id=batch_id,
        from_status="assessed",
        to_status="approved",
        fields={"approved_by": actor},
    )


def reject_batch(store: Store, *, actor: str, batch_id: int) -> ArchiveBatch:
    return _transition(
        store,
        actor=actor,
        batch_id=batch_id,
        from_status="assessed",
        to_status="rejected",
        fields={"approved_by": actor},
    )


def complete_batch(
    store: Store, *, actor: str, batch_id: int, completed_on: str, archived: int
) -> ArchiveBatch:
    """Record completion with the count actually archived.

    The archived count may not exceed the assessed eligible count
    minus held records: archiving a held record, or more than was
    assessed, means the batch was not followed.
    """
    day = parse_date("completed_on", completed_on)
    batch = get_batch(store, batch_id)
    if archived < 0:
        raise ValidationError("archived must not be negative")
    if archived > batch.eligible - batch.held:
        raise BlockedError(
            f"archived {archived} exceeds eligible minus held "
            f"({batch.eligible} - {batch.held}) for batch {batch.code}"
        )
    return _transition(
        store,
        actor=actor,
        batch_id=batch_id,
        from_status="approved",
        to_status="completed",
        fields={"completed_on": day.isoformat(), "archived": archived},
    )


def archive_summary(store: Store) -> dict[str, object]:
    """Batch counts by status and total records archived to date."""
    rows = store.query_all(
        "SELECT status, COUNT(*) AS batches, SUM(archived) AS archived"
        " FROM archive_batches GROUP BY status ORDER BY status"
    )
    by_status = {str(row["status"]): int(row["batches"]) for row in rows}
    return {
        "batches_by_status": by_status,
        "total_batches": sum(by_status.values()),
        "records_archived": sum(int(row["archived"] or 0) for row in rows),
        "active_holds": int(
            records.require_row(
                store,
                "SELECT COUNT(*) AS total FROM legal_holds WHERE status = 'active'",
                (),
                "hold count query returned no row",
            )["total"]
        ),
    }
