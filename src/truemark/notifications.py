"""Customer notification batches: queued, exportable, audited.

Nothing is sent from here. Generation builds a batch of notices
with stable dedupe keys, so re-running a generator for the same
period never queues the same notice twice. Export renders the
batch for whatever channel the laboratory actually uses, and
acknowledgement records that a notice was handled.
"""

from datetime import date
from typing import NamedTuple

from truemark.dates import parse_date
from truemark.errors import BlockedError, ValidationError
from truemark.records import (
    audit_change,
    audit_created,
    ensure_unique_code,
    get_record,
    insert_fields,
    list_filtered,
    list_records,
    require_status,
    update_fields,
    validate_status,
)
from truemark.store import Store
from truemark.validation import require_code, require_text

KINDS = ("due_reminder", "certificate_ready", "overdue_digest")


class NotificationBatch(NamedTuple):
    id: int
    code: str
    kind: str
    created_on: date
    created_by: str
    status: str
    exported_on: date | None


class Notification(NamedTuple):
    id: int
    batch_id: int
    dedupe_key: str
    recipient: str
    subject: str
    body: str
    entity_type: str
    entity_id: int
    status: str
    acknowledged_on: date | None


_BATCH_COLUMNS = "id, code, kind, created_on, created_by, status, exported_on"
_COLUMNS = (
    "id, batch_id, dedupe_key, recipient, subject, body,"
    " entity_type, entity_id, status, acknowledged_on"
)


def create_batch(
    store: Store, *, actor: str, code: str, kind: str, created_on: str
) -> NotificationBatch:
    if kind not in KINDS:
        raise ValidationError(f"kind must be one of: {', '.join(KINDS)}")
    cleaned = require_code("code", code)
    created = parse_date("created_on", created_on)
    with store.mutation(actor) as actor:
        ensure_unique_code(store, "notification_batches", cleaned, "notification batch")
        batch_id = insert_fields(
            store,
            "notification_batches",
            {"code": cleaned, "kind": kind, "created_on": created.isoformat(), "created_by": actor},
        )
        audit_created(
            store, actor=actor, entity_type="notification_batch", entity_id=batch_id, code=cleaned
        )
    return get_batch(store, batch_id)


def get_batch(store: Store, batch_id: int) -> NotificationBatch:
    return get_record(
        store,
        NotificationBatch,
        "notification_batches",
        _BATCH_COLUMNS,
        batch_id,
        "notification batch",
    )


def list_batches(
    store: Store,
    *,
    kind: str | None = None,
    status: str | None = None,
    limit: int | None = None,
    offset: int = 0,
) -> list[NotificationBatch]:
    if kind is not None and kind not in KINDS:
        raise ValidationError(f"kind must be one of: {', '.join(KINDS)}")
    validate_status("notification batch", status, ("generated", "exported"))
    return list_filtered(
        store,
        NotificationBatch,
        "notification_batches",
        _BATCH_COLUMNS,
        [("kind", kind), ("status", status)],
        "created_on DESC, code",
        (limit, offset),
    )


def queue_notice(
    store: Store,
    *,
    actor: str,
    batch_id: int,
    dedupe_key: str,
    recipient: str,
    subject: str,
    body: str,
    entity_type: str,
    entity_id: int,
) -> Notification | None:
    """Queue one notice; returns None when the dedupe key exists.

    Idempotency is the point: generators can be re-run safely and
    only genuinely new notices land in the batch.
    """
    key = require_text("dedupe_key", dedupe_key, max_length=200)
    with store.mutation(actor) as actor:
        batch = get_batch(store, batch_id)
        require_status("notification batch", batch.code, batch.status, "generated")
        existing = store.query_one("SELECT id FROM notifications WHERE dedupe_key = ?", (key,))
        if existing is not None:
            return None
        notice_id = insert_fields(
            store,
            "notifications",
            {
                "batch_id": batch_id,
                "dedupe_key": key,
                "recipient": require_text("recipient", recipient, max_length=200),
                "subject": require_text("subject", subject, max_length=200),
                "body": require_text("body", body, max_length=4000),
                "entity_type": entity_type,
                "entity_id": entity_id,
            },
        )
        audit_change(store, actor, "notification.queue", "notification_batch", batch_id, key)
    return get_notice(store, notice_id)


def get_notice(store: Store, notice_id: int) -> Notification:
    return get_record(store, Notification, "notifications", _COLUMNS, notice_id, "notification")


def list_notices(store: Store, batch_id: int, *, status: str | None = None) -> list[Notification]:
    get_batch(store, batch_id)
    validate_status("notification", status, ("queued", "exported", "acknowledged"))
    return list_filtered(
        store,
        Notification,
        "notifications",
        _COLUMNS,
        [("batch_id", batch_id), ("status", status)],
        "recipient, subject",
    )


def acknowledge_notice(
    store: Store, *, actor: str, notice_id: int, acknowledged_on: str
) -> Notification:
    day = parse_date("acknowledged_on", acknowledged_on)
    with store.mutation(actor) as actor:
        notice = get_notice(store, notice_id)
        if notice.status == "acknowledged":
            raise BlockedError(f"notification {notice.dedupe_key} already acknowledged")
        update_fields(
            store,
            "notifications",
            notice_id,
            {"status": "acknowledged", "acknowledged_on": day.isoformat()},
        )
        audit_change(
            store,
            actor,
            "notification.acknowledge",
            "notification_batch",
            notice.batch_id,
            notice.dedupe_key,
        )
    return get_notice(store, notice_id)


def batch_counts(store: Store, batch_id: int) -> dict[str, int]:
    """Notice counts by status for one batch, zeroes included."""
    get_batch(store, batch_id)
    rows = list_records(
        store,
        _StatusCount,
        "SELECT status, COUNT(*) AS total FROM notifications WHERE batch_id = ? GROUP BY status",
        (batch_id,),
    )
    counts = {"queued": 0, "exported": 0, "acknowledged": 0}
    for row in rows:
        counts[row.status] = row.total
    counts["total"] = sum(counts.values())
    return counts


class _StatusCount(NamedTuple):
    status: str
    total: int
