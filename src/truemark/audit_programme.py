"""Annual audit programme coverage and finding ageing.

Management review needs to see whether the planned programme
actually covered every branch and clause area during the year,
and how long open findings have been waiting for closure.
Coverage is reported per branch and per clause so gaps in the
programme are visible before the next planning cycle starts.
"""

from typing import NamedTuple

from truemark.dates import parse_date
from truemark.store import Store
from truemark.validation import require_text


class ClauseCoverage(NamedTuple):
    clause: str
    findings: int
    open_findings: int
    major_findings: int


class BranchCoverage(NamedTuple):
    branch_code: str
    audits_planned: int
    audits_completed: int
    findings_raised: int


class FindingAge(NamedTuple):
    code: str
    severity: str
    raised_on: str
    age_days: int
    bucket: str


def clause_coverage(store: Store, *, year: int) -> list[ClauseCoverage]:
    """Findings per clause for audits planned in ``year``."""
    rows = store.query_all(
        "SELECT f.clause AS clause, COUNT(*) AS total,"
        " SUM(CASE WHEN f.status = 'open' THEN 1 ELSE 0 END) AS open_count,"
        " SUM(CASE WHEN f.severity = 'major' THEN 1 ELSE 0 END) AS major_count"
        " FROM audit_findings f JOIN internal_audits a ON a.id = f.audit_id"
        " WHERE substr(a.planned_on, 1, 4) = ? AND f.clause <> ''"
        " GROUP BY f.clause ORDER BY f.clause",
        (f"{year:04d}",),
    )
    return [
        ClauseCoverage(
            str(r["clause"]), int(r["total"]), int(r["open_count"]), int(r["major_count"])
        )
        for r in rows
    ]


def branch_coverage(store: Store, *, year: int) -> list[BranchCoverage]:
    """Planned vs completed audits per branch for ``year``."""
    rows = store.query_all(
        "SELECT COALESCE(b.code, 'UNSCOPED') AS branch_code, COUNT(*) AS planned,"
        " SUM(CASE WHEN a.status = 'completed' THEN 1 ELSE 0 END) AS completed,"
        " (SELECT COUNT(*) FROM audit_findings f WHERE f.audit_id = a.id) AS findings"
        " FROM internal_audits a LEFT JOIN branches b ON b.id = a.branch_id"
        " WHERE substr(a.planned_on, 1, 4) = ?"
        " GROUP BY branch_code, a.id ORDER BY branch_code",
        (f"{year:04d}",),
    )
    totals: dict[str, list[int]] = {}
    for row in rows:
        bucket = totals.setdefault(str(row["branch_code"]), [0, 0, 0])
        bucket[0] += int(row["planned"])
        bucket[1] += int(row["completed"])
        bucket[2] += int(row["findings"])
    return [BranchCoverage(code, *values) for code, values in sorted(totals.items())]


def _bucket(age_days: int) -> str:
    if age_days <= 30:
        return "0-30"
    if age_days <= 90:
        return "31-90"
    if age_days <= 180:
        return "91-180"
    return "over-180"


def finding_ageing(store: Store, *, as_of: str) -> list[FindingAge]:
    """Open findings with age buckets, oldest first."""
    day = parse_date("as_of", as_of)
    rows = store.query_all(
        "SELECT code, severity, raised_on FROM audit_findings"
        " WHERE status = 'open' ORDER BY raised_on, code"
    )
    result: list[FindingAge] = []
    for row in rows:
        raised = parse_date("raised_on", str(row["raised_on"]))
        age = (day - raised).days
        result.append(
            FindingAge(
                str(row["code"]), str(row["severity"]), raised.isoformat(), age, _bucket(age)
            )
        )
    return result


def programme_completion(store: Store, *, year: int) -> dict[str, object]:
    """Headline completion figures for the year's audit programme."""
    require_text("year", str(year))
    rows = store.query_all(
        "SELECT status, COUNT(*) AS total FROM internal_audits"
        " WHERE substr(planned_on, 1, 4) = ? GROUP BY status",
        (f"{year:04d}",),
    )
    counts = {str(r["status"]): int(r["total"]) for r in rows}
    planned_total = sum(counts.values())
    completed = counts.get("completed", 0)
    percent = round(100.0 * completed / planned_total, 1) if planned_total else 0.0
    return {
        "year": year,
        "planned": planned_total,
        "completed": completed,
        "cancelled": counts.get("cancelled", 0),
        "completion_percent": percent,
    }
