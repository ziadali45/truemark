"""Notification acknowledgement and batch counts."""

from typing import NamedTuple

from truemark import records
from truemark.dates import parse_date
from truemark.errors import BlockedError
from truemark.notifications import Notification, get_batch, get_notice
from truemark.store import Store


class _StatusCount(NamedTuple):
    status: str
    total: int


def acknowledge_notice(
    store: Store, *, actor: str, notice_id: int, acknowledged_on: str
) -> Notification:
    day = parse_date("acknowledged_on", acknowledged_on)
    with store.mutation(actor) as actor:
        notice = get_notice(store, notice_id)
        if notice.status == "acknowledged":
            raise BlockedError(f"notification {notice.dedupe_key} already acknowledged")
        records.update_fields(
            store,
            "notifications",
            notice_id,
            {"status": "acknowledged", "acknowledged_on": day.isoformat()},
        )
        records.audit_change(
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
    rows = records.list_records(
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
