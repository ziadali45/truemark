"""Audit findings: raised during an audit, closed with evidence.

Severity follows the usual internal-audit scale: an observation is
an improvement opportunity, a minor finding is an isolated lapse,
a major finding is a systemic breakdown or a missing control.
Findings carry the standard clause they were raised against and
the objective evidence sampled, so a later auditor can retrace
exactly what was seen. Closure requires a note and, where CAPA
actions exist, their independent verification first.
"""

from datetime import date
from typing import NamedTuple

from truemark import records
from truemark.audits import get_audit
from truemark.dates import parse_date
from truemark.errors import BlockedError, ValidationError
from truemark.store import Store
from truemark.validation import optional_text, require_code, require_text

SEVERITIES = ("observation", "minor", "major")


class AuditFinding(NamedTuple):
    id: int
    audit_id: int
    code: str
    clause: str
    severity: str
    description: str
    evidence: str
    status: str
    raised_on: date
    closed_on: date | None = None
    closure_note: str = ""


_COLUMNS = (
    "id, audit_id, code, clause, severity, description, evidence, status,"
    " raised_on, closed_on, closure_note"
)


def raise_finding(
    store: Store,
    *,
    actor: str,
    audit_id: int,
    code: str,
    severity: str,
    description: str,
    raised_on: str,
    clause: str = "",
    evidence: str = "",
) -> AuditFinding:
    cleaned_code = require_code("code", code)
    if severity not in SEVERITIES:
        raise ValidationError(f"severity must be one of: {', '.join(SEVERITIES)}")
    raised = parse_date("raised_on", raised_on)
    with store.mutation(actor) as actor:
        audit = get_audit(store, audit_id)
        if audit.status not in ("planned", "in_progress"):
            raise BlockedError(f"audit {audit.code} is {audit.status}; findings are frozen")
        records.ensure_unique_code(store, "audit_findings", cleaned_code, "finding")
        finding_id = store.insert(
            "INSERT INTO audit_findings (audit_id, code, clause, severity, description,"
            " evidence, raised_on) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                audit_id,
                cleaned_code,
                optional_text("clause", clause, max_length=64),
                severity,
                require_text("description", description, max_length=1000),
                optional_text("evidence", evidence, max_length=1000),
                raised.isoformat(),
            ),
        )
        records.audit_change(
            store, actor, "finding.raise", "audit_finding", finding_id, cleaned_code
        )
    return get_finding(store, finding_id)


def get_finding(store: Store, finding_id: int) -> AuditFinding:
    return records.get_record(
        store, AuditFinding, "audit_findings", _COLUMNS, finding_id, "finding"
    )


def list_findings(
    store: Store,
    *,
    audit_id: int | None = None,
    status: str | None = None,
    limit: int | None = None,
    offset: int = 0,
) -> list[AuditFinding]:
    records.validate_status("finding", status, ("open", "closed"))
    return records.list_page(
        store,
        AuditFinding,
        f"SELECT {_COLUMNS} FROM audit_findings WHERE (? IS NULL OR audit_id = ?)"
        " AND (? IS NULL OR status = ?) ORDER BY raised_on, code",
        (audit_id, audit_id, status, status),
        limit=limit,
        offset=offset,
    )


def close_finding(
    store: Store, *, actor: str, finding_id: int, closed_on: str, closure_note: str
) -> AuditFinding:
    closed = parse_date("closed_on", closed_on)
    note = require_text("closure_note", closure_note, max_length=1000)
    with store.mutation(actor) as actor:
        finding = get_finding(store, finding_id)
        records.require_status("finding", finding.code, finding.status, "open")
        if closed < finding.raised_on:
            raise ValidationError("closed_on is before raised_on")
        unverified = records.count_where(
            store,
            "SELECT COUNT(*) FROM capa_actions WHERE finding_id = ? AND status IN ('open', 'done')",
            (finding_id,),
        )
        if unverified > 0:
            raise BlockedError(f"finding {finding.code} has {unverified} unverified CAPA action(s)")
        records.update_fields(
            store,
            "audit_findings",
            finding_id,
            {
                "status": "closed",
                "closed_on": closed.isoformat(),
                "closure_note": note,
            },
        )
        records.audit_change(
            store, actor, "finding.close", "audit_finding", finding_id, finding.code
        )
    return get_finding(store, finding_id)
