"""Audit programme reporting: overdue CAPA, finding aging, summaries.

Management review needs three numbers quickly: what is overdue,
what is still open, and what is coming next in the programme.
These reports answer exactly that from the audit, finding and
CAPA registers without inventing a separate tracking spreadsheet.
Days-overdue is computed against an explicit as-of date so the
same report is reproducible later.
"""

from datetime import date
from typing import NamedTuple

from truemark.audits import get_audit
from truemark.dates import parse_date
from truemark.errors import ValidationError
from truemark.store import Store


class OverdueCapa(NamedTuple):
    code: str
    kind: str
    owner: str
    due_on: date
    days_overdue: int
    finding_code: str
    status: str


class AuditSummary(NamedTuple):
    audit_code: str
    status: str
    findings: int
    open_findings: int
    major_findings: int
    capa_actions: int
    capa_verified: int
    capa_overdue: int


def overdue_capa(store: Store, *, as_of: str) -> list[OverdueCapa]:
    day = parse_date("as_of", as_of)
    rows = store.query_all(
        """
        SELECT c.code, c.kind, c.owner, c.due_on, c.status,
               COALESCE(f.code, '') AS finding_code
        FROM capa_actions c
        LEFT JOIN audit_findings f ON f.id = c.finding_id
        WHERE c.status IN ('open', 'done') AND c.due_on < ?
        ORDER BY c.due_on, c.code
        """,
        (day.isoformat(),),
    )
    return [
        OverdueCapa(
            code=str(r["code"]),
            kind=str(r["kind"]),
            owner=str(r["owner"]),
            due_on=date.fromisoformat(str(r["due_on"])),
            days_overdue=(day - date.fromisoformat(str(r["due_on"]))).days,
            finding_code=str(r["finding_code"]),
            status=str(r["status"]),
        )
        for r in rows
    ]


def audit_summary(store: Store, audit_id: int, *, as_of: str) -> AuditSummary:
    day = parse_date("as_of", as_of)
    audit = get_audit(store, audit_id)
    row = store.query_one(
        """
        SELECT
          (SELECT COUNT(*) FROM audit_findings WHERE audit_id = ?) AS findings,
          (SELECT COUNT(*) FROM audit_findings WHERE audit_id = ? AND status = 'open')
            AS open_findings,
          (SELECT COUNT(*) FROM audit_findings
             WHERE audit_id = ? AND severity = 'major') AS major_findings,
          (SELECT COUNT(*) FROM capa_actions c JOIN audit_findings f ON f.id = c.finding_id
             WHERE f.audit_id = ?) AS capa_actions,
          (SELECT COUNT(*) FROM capa_actions c JOIN audit_findings f ON f.id = c.finding_id
             WHERE f.audit_id = ? AND c.status = 'verified') AS capa_verified,
          (SELECT COUNT(*) FROM capa_actions c JOIN audit_findings f ON f.id = c.finding_id
             WHERE f.audit_id = ? AND c.status IN ('open', 'done') AND c.due_on < ?)
            AS capa_overdue
        """,
        (audit_id, audit_id, audit_id, audit_id, audit_id, audit_id, day.isoformat()),
    )
    if row is None:  # pragma: no cover - aggregate always returns a row
        raise ValidationError("audit summary query returned no row")
    return AuditSummary(
        audit_code=audit.code,
        status=audit.status,
        findings=int(row["findings"]),
        open_findings=int(row["open_findings"]),
        major_findings=int(row["major_findings"]),
        capa_actions=int(row["capa_actions"]),
        capa_verified=int(row["capa_verified"]),
        capa_overdue=int(row["capa_overdue"]),
    )


class UpcomingAudit(NamedTuple):
    code: str
    title: str
    lead_auditor: str
    planned_on: date
    days_until: int


def upcoming_audits(store: Store, *, as_of: str, within_days: int = 90) -> list[UpcomingAudit]:
    day = parse_date("as_of", as_of)
    if isinstance(within_days, bool) or within_days < 0:
        raise ValidationError(f"within_days must not be negative, got {within_days}")
    rows = store.query_all(
        """
        SELECT code, title, lead_auditor, planned_on,
               CAST(julianday(planned_on) - julianday(?) AS INTEGER) AS days_until
        FROM internal_audits
        WHERE status = 'planned'
          AND julianday(planned_on) - julianday(?) BETWEEN 0 AND ?
        ORDER BY planned_on, code
        """,
        (day.isoformat(), day.isoformat(), within_days),
    )
    return [
        UpcomingAudit(
            code=str(r["code"]),
            title=str(r["title"]),
            lead_auditor=str(r["lead_auditor"]),
            planned_on=date.fromisoformat(str(r["planned_on"])),
            days_until=int(r["days_until"]),
        )
        for r in rows
    ]
