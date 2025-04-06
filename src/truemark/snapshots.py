"""Scheduled report snapshots: capture now, compare later.

A snapshot freezes headline figures as JSON on a date, so
management review can compare this quarter against last without
reconstructing history from audit logs. Payloads are flat
numeric maps, which makes comparison a simple delta per key.
"""

import json
from datetime import date
from typing import NamedTuple

from truemark import records
from truemark.authorizations_report import unauthorized_procedures
from truemark.certifications_report import credential_coverage
from truemark.dates import parse_date
from truemark.errors import ValidationError
from truemark.reports_summary import lab_summary
from truemark.scheduling import due_instruments, overdue_escalations
from truemark.store import Store
from truemark.validation import require_code

KINDS = ("lab_summary", "operations", "quality")


class Snapshot(NamedTuple):
    id: int
    code: str
    kind: str
    as_of: date
    payload: str
    created_by: str


class SnapshotDelta(NamedTuple):
    key: str
    before: float
    after: float
    change: float


_COLUMNS = "id, code, kind, as_of, payload, created_by"


def _operations_payload(store: Store, day: date) -> dict[str, float]:
    due = due_instruments(store, as_of=day, within_days=30)
    escalations = overdue_escalations(store, as_of=day)
    payload: dict[str, float] = {
        "due_within_30_days": float(len(due)),
        "overdue_instruments": float(sum(1 for item in due if item.overdue)),
        "overdue_jobs": float(len(escalations)),
        "worst_overdue_days": float(max((i.days_overdue for i in escalations), default=0)),
    }
    for level in ("warning", "escalated", "critical"):
        payload[f"overdue_{level}"] = float(sum(1 for item in escalations if item.level == level))
    rows = store.query_all("SELECT status, COUNT(*) AS total FROM calibration_jobs GROUP BY status")
    for row in rows:
        payload[f"jobs_{row['status']}"] = float(row["total"])
    return payload


def _quality_payload(store: Store, day: date) -> dict[str, float]:
    coverage = credential_coverage(store, as_of=day.isoformat())
    counts = {
        "open_findings": "SELECT COUNT(*) AS n FROM audit_findings WHERE status = 'open'",
        "open_major_findings": (
            "SELECT COUNT(*) AS n FROM audit_findings WHERE status = 'open' AND severity = 'major'"
        ),
        "overdue_capa": (
            "SELECT COUNT(*) AS n FROM capa_actions WHERE status IN ('open', 'done') AND due_on < ?"
        ),
        "open_nonconformances": ("SELECT COUNT(*) AS n FROM nonconformances WHERE status = 'open'"),
        "documents_review_overdue": (
            "SELECT COUNT(*) AS n FROM document_revisions"
            " WHERE status = 'approved' AND next_review_on < ?"
        ),
    }
    payload: dict[str, float] = {}
    for key, sql in counts.items():
        params = (day.isoformat(),) if "?" in sql else ()
        row = store.query_one(sql, params)
        payload[key] = float(row["n"]) if row is not None else 0.0
    payload["unauthorized_procedures"] = float(
        len(unauthorized_procedures(store, as_of=day.isoformat()))
    )
    for key in (
        "certifications_current",
        "certifications_lapsed",
        "authorizations_current",
        "authorizations_lapsed",
    ):
        payload[key] = float(coverage[key])  # type: ignore[arg-type]
    return payload


def capture_snapshot(store: Store, *, actor: str, code: str, kind: str, as_of: str) -> Snapshot:
    if kind not in KINDS:
        raise ValidationError(f"kind must be one of: {', '.join(KINDS)}")
    cleaned = require_code("code", code)
    day = parse_date("as_of", as_of)
    if kind == "lab_summary":
        summary = lab_summary(store, as_of=day)
        payload = {
            key: float(value) for key, value in summary._asdict().items() if value is not None
        }
    elif kind == "operations":
        payload = _operations_payload(store, day)
    else:
        payload = _quality_payload(store, day)
    with store.mutation(actor) as actor:
        records.ensure_unique_code(store, "report_snapshots", cleaned, "snapshot")
        snapshot_id = records.insert_fields(
            store,
            "report_snapshots",
            {
                "code": cleaned,
                "kind": kind,
                "as_of": day.isoformat(),
                "payload": json.dumps(payload, sort_keys=True),
                "created_by": actor,
            },
        )
        records.audit_created(
            store, actor=actor, entity_type="report_snapshot", entity_id=snapshot_id, code=cleaned
        )
    return get_snapshot(store, snapshot_id)


def get_snapshot(store: Store, snapshot_id: int) -> Snapshot:
    return records.get_record(
        store, Snapshot, "report_snapshots", _COLUMNS, snapshot_id, "snapshot"
    )


def list_snapshots(
    store: Store, *, kind: str | None = None, limit: int | None = None, offset: int = 0
) -> list[Snapshot]:
    if kind is not None and kind not in KINDS:
        raise ValidationError(f"kind must be one of: {', '.join(KINDS)}")
    return records.list_filtered(
        store,
        Snapshot,
        "report_snapshots",
        _COLUMNS,
        [("kind", kind)],
        "as_of DESC, code",
        (limit, offset),
    )


def snapshot_payload(snapshot: Snapshot) -> dict[str, float]:
    parsed = json.loads(snapshot.payload)
    return {str(key): float(value) for key, value in parsed.items()}


def compare_snapshots(store: Store, *, before_id: int, after_id: int) -> list[SnapshotDelta]:
    """Per-key numeric deltas; kinds must match."""
    before = get_snapshot(store, before_id)
    after = get_snapshot(store, after_id)
    if before.kind != after.kind:
        raise ValidationError(f"cannot compare {before.kind} snapshot with {after.kind} snapshot")
    before_values = snapshot_payload(before)
    after_values = snapshot_payload(after)
    deltas: list[SnapshotDelta] = []
    for key in sorted(set(before_values) | set(after_values)):
        old = before_values.get(key, 0.0)
        new = after_values.get(key, 0.0)
        deltas.append(SnapshotDelta(key, old, new, round(new - old, 6)))
    return deltas
