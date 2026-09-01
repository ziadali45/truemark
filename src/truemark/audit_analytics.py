"""Audit analytics: closure pace, auditors and evidence quality.

Trend reporting follows clauses over time; analytics judges
the audit system itself. Closure pace separates severities
that close from severities that linger, auditor load names
whose audits find majors and whose never do, and evidence
quality counts findings an external assessor could not
retrace because clause or evidence was never recorded.

An auditor who never raises a major across several audits
may be auditing healthy areas, but the pattern is named
so management can check rather than assume. Scope load
ages from the last completed audit, not the last planned
one, because a programme that is always scheduled and
never finished provides no assurance at all.
"""

from statistics import median
from typing import NamedTuple

from truemark.audit_findings import SEVERITIES, AuditFinding, list_findings
from truemark.audits import InternalAudit, list_audits
from truemark.dates import parse_date
from truemark.store import Store


def _findings(store: Store) -> list[AuditFinding]:
    return list_findings(store, limit=None)


class ClosurePace(NamedTuple):
    severity: str
    raised: int
    closed: int
    open_findings: int
    median_close_days: float | None
    oldest_open_days: int | None
    verdict: str


def closure_pace(store: Store, *, as_of: str) -> list[ClosurePace]:
    """Finding closure pace per severity.

    Majors lingering while observations close quickly is
    the classic audit-system failure: easy findings clear
    the statistics, hard ones age. Oldest open age sits
    beside the median so one ancient major cannot hide.
    """
    day = parse_date("as_of", as_of)
    findings = _findings(store)
    rows: list[ClosurePace] = []
    for severity in SEVERITIES:
        mine = [finding for finding in findings if finding.severity == severity]
        closed = [finding for finding in mine if finding.closed_on is not None]
        open_rows = [finding for finding in mine if finding.status == "open"]
        close_days = [
            (finding.closed_on - finding.raised_on).days
            for finding in closed
            if finding.closed_on is not None
        ]
        oldest = max(((day - f.raised_on).days for f in open_rows), default=None)
        if severity == "major" and oldest is not None and oldest > 180:
            verdict = "major findings ageing"
        elif mine and not closed:
            verdict = "nothing closed yet"
        elif open_rows and len(open_rows) * 2 > len(mine):
            verdict = "backlog growing"
        elif mine:
            verdict = "closing steadily"
        else:
            verdict = "none raised"
        rows.append(
            ClosurePace(
                severity=severity,
                raised=len(mine),
                closed=len(closed),
                open_findings=len(open_rows),
                median_close_days=float(median(close_days)) if close_days else None,
                oldest_open_days=oldest,
                verdict=verdict,
            )
        )
    return rows


class AuditorLoad(NamedTuple):
    lead_auditor: str
    audits: int
    completed: int
    findings: int
    majors: int
    findings_per_audit: float | None
    verdict: str


def auditor_load(store: Store) -> list[AuditorLoad]:
    """Audits and finding yield per lead auditor.

    An auditor who never raises a major across many audits
    is either auditing healthy areas or not looking; one
    who finds majors everywhere may be the only honest
    pair of eyes. Either way the pattern deserves a name.
    """
    audits = list_audits(store, limit=None)
    findings = _findings(store)
    by_audit: dict[int, list[AuditFinding]] = {}
    for finding in findings:
        by_audit.setdefault(finding.audit_id, []).append(finding)
    grouped: dict[str, list[InternalAudit]] = {}
    for audit in audits:
        grouped.setdefault(audit.lead_auditor, []).append(audit)
    rows: list[AuditorLoad] = []
    for auditor, mine in grouped.items():
        raised = [finding for audit in mine for finding in by_audit.get(audit.id, [])]
        majors = sum(1 for finding in raised if finding.severity == "major")
        completed = sum(1 for audit in mine if audit.status == "completed")
        if len(mine) >= 3 and majors == 0:
            verdict = "never finds a major"
        elif raised and majors * 2 > len(raised):
            verdict = "majors dominate findings"
        elif completed == 0 and mine:
            verdict = "audits never complete"
        else:
            verdict = "ordinary yield"
        rows.append(
            AuditorLoad(
                lead_auditor=auditor,
                audits=len(mine),
                completed=completed,
                findings=len(raised),
                majors=majors,
                findings_per_audit=round(len(raised) / len(mine), 2) if mine else None,
                verdict=verdict,
            )
        )
    return sorted(rows, key=lambda row: (-row.audits, row.lead_auditor))


class EvidenceQuality(NamedTuple):
    severity: str
    findings: int
    missing_clause: int
    missing_evidence: int
    complete_pct: float | None
    verdict: str


def evidence_quality(store: Store) -> list[EvidenceQuality]:
    """Findings missing the clause or evidence that retraces them."""
    findings = _findings(store)
    rows: list[EvidenceQuality] = []
    for severity in SEVERITIES:
        mine = [finding for finding in findings if finding.severity == severity]
        missing_clause = sum(1 for finding in mine if not finding.clause)
        missing_evidence = sum(1 for finding in mine if not finding.evidence)
        complete = sum(1 for finding in mine if finding.clause and finding.evidence)
        pct = round(100.0 * complete / len(mine), 1) if mine else None
        if severity == "major" and missing_evidence:
            verdict = "majors without evidence"
        elif pct is not None and pct < 50:
            verdict = "paperwork mostly missing"
        elif pct == 100.0:
            verdict = "fully retraceable"
        elif mine:
            verdict = "gaps to close"
        else:
            verdict = "none raised"
        rows.append(
            EvidenceQuality(
                severity=severity,
                findings=len(mine),
                missing_clause=missing_clause,
                missing_evidence=missing_evidence,
                complete_pct=pct,
                verdict=verdict,
            )
        )
    return rows


class AuditScopeLoad(NamedTuple):
    scope: str
    audits: int
    completed: int
    findings: int
    majors: int
    last_completed_on: str | None
    verdict: str


def scope_load(store: Store, *, as_of: str) -> list[AuditScopeLoad]:
    """Audit attention per scope text, staleness included."""
    day = parse_date("as_of", as_of)
    findings = _findings(store)
    by_audit: dict[int, list[AuditFinding]] = {}
    for finding in findings:
        by_audit.setdefault(finding.audit_id, []).append(finding)
    grouped: dict[str, list[InternalAudit]] = {}
    for audit in list_audits(store, limit=None):
        grouped.setdefault(audit.scope, []).append(audit)
    rows: list[AuditScopeLoad] = []
    for scope, audits in grouped.items():
        raised = [finding for audit in audits for finding in by_audit.get(audit.id, [])]
        majors = sum(1 for finding in raised if finding.severity == "major")
        completed_dates = [audit.completed_on for audit in audits if audit.completed_on is not None]
        last = max(completed_dates) if completed_dates else None
        if last is None:
            verdict = "never completed"
        elif (day - last).days > 365:
            verdict = "stale coverage"
        elif majors and len(audits) >= 3:
            verdict = "audited often, still majors"
        else:
            verdict = "ordinary attention"
        rows.append(
            AuditScopeLoad(
                scope=scope,
                audits=len(audits),
                completed=len(completed_dates),
                findings=len(raised),
                majors=majors,
                last_completed_on=last.isoformat() if last else None,
                verdict=verdict,
            )
        )
    rank = {"never completed": 0, "stale coverage": 1}
    return sorted(rows, key=lambda row: (rank.get(row.verdict, 2), row.scope))


class FindingAgeBucket(NamedTuple):
    bucket: str
    open_findings: int
    majors: int
    share_pct: float | None
    verdict: str


def finding_ageing_buckets(store: Store, *, as_of: str) -> list[FindingAgeBucket]:
    """Open findings by age band, majors counted inside each."""
    day = parse_date("as_of", as_of)
    open_rows = [finding for finding in _findings(store) if finding.status == "open"]
    bands = (
        ("under 30 days", 0, 30),
        ("30 to 90 days", 30, 90),
        ("90 to 180 days", 90, 180),
        ("over 180 days", 180, None),
    )
    rows: list[FindingAgeBucket] = []
    for name, low, high in bands:
        mine = [
            finding
            for finding in open_rows
            if (day - finding.raised_on).days >= low
            and (high is None or (day - finding.raised_on).days < high)
        ]
        majors = sum(1 for finding in mine if finding.severity == "major")
        if name == "over 180 days" and majors:
            verdict = "ancient majors open"
        elif name == "over 180 days" and mine:
            verdict = "closure system stalled"
        elif mine:
            verdict = "ageing normally"
        else:
            verdict = "empty band"
        rows.append(
            FindingAgeBucket(
                bucket=name,
                open_findings=len(mine),
                majors=majors,
                share_pct=round(100.0 * len(mine) / len(open_rows), 1) if open_rows else None,
                verdict=verdict,
            )
        )
    return rows
