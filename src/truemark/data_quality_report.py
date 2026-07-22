"""Data-quality reporting over evaluation runs and findings.

Reports read the stored snapshots, never re-run checks: the
quality review argues from the same evidence the findings were
raised on. The default run is the latest one; naming a run
reads that snapshot exactly as it was left.
"""

from typing import NamedTuple

from truemark.data_quality import DataQualityRun, get_run, latest_run
from truemark.errors import BlockedError
from truemark.sql_ident import BreakdownColumn, breakdown_column
from truemark.store import Store


class RunSummary(NamedTuple):
    run_id: int
    as_of: str
    rules_evaluated: int
    findings_count: int
    open_count: int
    acknowledged_count: int
    resolved_count: int
    waived_count: int
    critical_open: int
    high_open: int
    oldest_age_days: int | None
    resolution_pct: float | None


class BreakdownRow(NamedTuple):
    key: str
    findings: int
    open_findings: int
    oldest_age_days: int | None


def resolve_run(store: Store, run_id: int | None) -> DataQualityRun:
    """The named run, or the latest; remediation shares this choice."""
    if run_id is not None:
        return get_run(store, run_id)
    run = latest_run(store)
    if run is None:
        raise BlockedError("no data-quality runs yet; evaluate first")
    return run


def run_summary(store: Store, run_id: int | None = None) -> RunSummary:
    """One run's finding counts by status, with resolution share."""
    run = resolve_run(store, run_id)
    row = store.query_one(
        "SELECT SUM(status = 'open') AS open_count,"
        " SUM(status = 'acknowledged') AS ack_count,"
        " SUM(status = 'resolved') AS resolved_count,"
        " SUM(status = 'waived') AS waived_count,"
        " SUM(status IN ('open', 'acknowledged') AND severity = 'critical') AS critical_open,"
        " SUM(status IN ('open', 'acknowledged') AND severity = 'high') AS high_open,"
        " MAX(CASE WHEN status IN ('open', 'acknowledged') THEN age_days END) AS oldest"
        " FROM data_quality_findings WHERE run_id = ?",
        (run.id,),
    )
    names = ("open_count", "ack_count", "resolved_count", "waived_count")
    counts = (
        {key: int(row[key] or 0) for key in (*names, "critical_open", "high_open")} if row else {}
    )
    closed = counts.get("resolved_count", 0) + counts.get("waived_count", 0)
    pct = round(100.0 * closed / run.findings_count, 1) if run.findings_count else None
    return RunSummary(
        run_id=run.id,
        as_of=run.as_of.isoformat(),
        rules_evaluated=run.rules_evaluated,
        findings_count=run.findings_count,
        open_count=counts.get("open_count", 0),
        acknowledged_count=counts.get("ack_count", 0),
        resolved_count=counts.get("resolved_count", 0),
        waived_count=counts.get("waived_count", 0),
        critical_open=counts.get("critical_open", 0),
        high_open=counts.get("high_open", 0),
        oldest_age_days=None if row is None or row["oldest"] is None else int(row["oldest"]),
        resolution_pct=pct,
    )


def _breakdown(store: Store, run_id: int | None, column: BreakdownColumn) -> list[BreakdownRow]:
    column = breakdown_column(column)
    run = resolve_run(store, run_id)
    rows = store.query_all(
        f"SELECT {column} AS key, COUNT(*) AS findings,"
        " SUM(status IN ('open', 'acknowledged')) AS open_findings,"
        " MAX(CASE WHEN status IN ('open', 'acknowledged') THEN age_days END) AS oldest"
        f" FROM data_quality_findings WHERE run_id = ? GROUP BY {column}"
        " ORDER BY open_findings DESC, findings DESC, key",
        (run.id,),
    )
    return [
        BreakdownRow(
            key=str(row["key"]),
            findings=int(row["findings"]),
            open_findings=int(row["open_findings"] or 0),
            oldest_age_days=None if row["oldest"] is None else int(row["oldest"]),
        )
        for row in rows
    ]


def severity_breakdown(store: Store, run_id: int | None = None) -> list[BreakdownRow]:
    """Findings per severity in one run, most open first."""
    return _breakdown(store, run_id, "severity")


def entity_breakdown(store: Store, run_id: int | None = None) -> list[BreakdownRow]:
    """Findings per entity kind in one run, most open first."""
    return _breakdown(store, run_id, "entity_kind")


class RuleEffectiveness(NamedTuple):
    rule_code: str
    entity_kind: str
    check_kind: str
    severity: str
    runs: int
    findings: int
    open_findings: int
    resolved: int
    waived: int
    resolution_pct: float | None


def rule_effectiveness(store: Store) -> list[RuleEffectiveness]:
    """Per-rule yield across every run: noisy rules surface here.

    A rule that fires constantly and is mostly waived is
    measuring the wrong thing; a rule that never fires may be
    guarding a door nobody uses. Both read off this table.
    """
    rows = store.query_all(
        "SELECT r.code, r.entity_kind, r.check_kind, r.severity,"
        " COUNT(DISTINCT f.run_id) AS runs, COUNT(f.id) AS findings,"
        " SUM(f.status IN ('open', 'acknowledged')) AS open_findings,"
        " SUM(f.status = 'resolved') AS resolved, SUM(f.status = 'waived') AS waived"
        " FROM data_quality_rules r"
        " LEFT JOIN data_quality_findings f ON f.rule_id = r.id"
        " GROUP BY r.id, r.code, r.entity_kind, r.check_kind, r.severity"
        " ORDER BY findings DESC, r.code"
    )
    result: list[RuleEffectiveness] = []
    for row in rows:
        findings = int(row["findings"])
        closed = int(row["resolved"] or 0) + int(row["waived"] or 0)
        result.append(
            RuleEffectiveness(
                rule_code=str(row["code"]),
                entity_kind=str(row["entity_kind"]),
                check_kind=str(row["check_kind"]),
                severity=str(row["severity"]),
                runs=int(row["runs"]),
                findings=findings,
                open_findings=int(row["open_findings"] or 0),
                resolved=int(row["resolved"] or 0),
                waived=int(row["waived"] or 0),
                resolution_pct=round(100.0 * closed / findings, 1) if findings else None,
            )
        )
    return result


class TrendRow(NamedTuple):
    run_id: int
    as_of: str
    rules_evaluated: int
    findings_count: int
    open_findings: int
    findings_delta: int | None


def run_trend(store: Store, *, limit: int = 12) -> list[TrendRow]:
    """Recent runs oldest-first with the finding-count movement."""
    if isinstance(limit, bool) or not 1 <= limit <= 100:
        raise BlockedError("limit must be between 1 and 100")
    rows = store.query_all(
        "SELECT r.id, r.as_of, r.rules_evaluated, r.findings_count,"
        " SUM(f.status IN ('open', 'acknowledged')) AS open_findings"
        " FROM data_quality_runs r"
        " LEFT JOIN data_quality_findings f ON f.run_id = r.id"
        " GROUP BY r.id, r.as_of, r.rules_evaluated, r.findings_count"
        " ORDER BY r.id DESC LIMIT ?",
        (limit,),
    )
    trend: list[TrendRow] = []
    previous: int | None = None
    for row in reversed(rows):
        findings = int(row["findings_count"])
        trend.append(
            TrendRow(
                run_id=int(row["id"]),
                as_of=str(row["as_of"]),
                rules_evaluated=int(row["rules_evaluated"]),
                findings_count=findings,
                open_findings=int(row["open_findings"] or 0),
                findings_delta=None if previous is None else findings - previous,
            )
        )
        previous = findings
    return trend
