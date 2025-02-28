"""Export notification batches as CSV, JSON or plain text.

Exporting marks queued notices and the batch as exported in the
same transaction that renders them, so an exported batch is
never silently re-exported as if it were new.
"""

import csv
import io
import json

from truemark.dates import parse_date
from truemark.errors import BlockedError, ValidationError
from truemark.notifications import Notification, get_batch, list_notices
from truemark.records import audit_change, require_status, update_fields
from truemark.store import Store

FORMATS = ("csv", "json", "text")


def _render_csv(batch_code: str, notices: list[Notification]) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(["batch", "recipient", "subject", "body", "entity_type", "entity_id"])
    for notice in notices:
        writer.writerow(
            [
                batch_code,
                notice.recipient,
                notice.subject,
                notice.body,
                notice.entity_type,
                notice.entity_id,
            ]
        )
    return buffer.getvalue()


def _render_json(batch_code: str, kind: str, notices: list[Notification]) -> str:
    payload = {
        "batch": batch_code,
        "kind": kind,
        "notices": [
            {
                "recipient": notice.recipient,
                "subject": notice.subject,
                "body": notice.body,
                "entity_type": notice.entity_type,
                "entity_id": notice.entity_id,
                "dedupe_key": notice.dedupe_key,
            }
            for notice in notices
        ],
    }
    return json.dumps(payload, indent=2, sort_keys=True) + "\n"


def _render_text(batch_code: str, kind: str, notices: list[Notification]) -> str:
    lines = [f"Notification batch {batch_code} ({kind}): {len(notices)} notice(s)", ""]
    for notice in notices:
        lines.append(f"To: {notice.recipient}")
        lines.append(f"Subject: {notice.subject}")
        lines.append(notice.body)
        lines.append("---")
    return "\n".join(lines) + "\n"


def export_batch(store: Store, *, actor: str, batch_id: int, format: str, exported_on: str) -> str:
    """Render queued notices and mark the batch exported."""
    if format not in FORMATS:
        raise ValidationError(f"format must be one of: {', '.join(FORMATS)}")
    day = parse_date("exported_on", exported_on)
    with store.mutation(actor) as actor:
        batch = get_batch(store, batch_id)
        require_status("notification batch", batch.code, batch.status, "generated")
        notices = list_notices(store, batch_id, status="queued")
        if not notices:
            raise BlockedError(f"batch {batch.code} has no queued notices to export")
        if format == "csv":
            rendered = _render_csv(batch.code, notices)
        elif format == "json":
            rendered = _render_json(batch.code, batch.kind, notices)
        else:
            rendered = _render_text(batch.code, batch.kind, notices)
        for notice in notices:
            update_fields(store, "notifications", notice.id, {"status": "exported"})
        update_fields(
            store,
            "notification_batches",
            batch_id,
            {"status": "exported", "exported_on": day.isoformat()},
        )
        audit_change(
            store,
            actor,
            "notification.export",
            "notification_batch",
            batch_id,
            f"{batch.code}:{format}:{len(notices)}",
        )
    return rendered
