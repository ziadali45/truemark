"""Data-quality reporting over evaluation runs and findings.

Reports read the stored snapshots, never re-run checks: the
quality review argues from the same evidence the findings were
raised on. The default run is the latest one; naming a run
reads that snapshot exactly as it was left.
"""

from typing import NamedTuple

from truemark.data_quality import DataQualityRun, get_run, latest_run
from truemark.errors import BlockedError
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


def _resolve_run(store: Store, run_id: int | None) -> DataQualityRun:
    if run_id is not None:
        return get_run(store, run_id)
    run = latest_run(store)
    if run is None:
        raise BlockedError("no data-quality runs yet; evaluate first")
    return run


def run_summary(store: Store, run_id: int | None = None) -> RunSummary:
    """One run's finding counts by status, with resolution share."""
    run = _resolve_run(store, run_id)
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


def _breakdown(store: Store, run_id: int | None, column: str) -> list[BreakdownRow]:
    if column not in ("severity", "entity_kind"):
        raise BlockedError(f"unsupported breakdown column: {column}")
    run = _resolve_run(store, run_id)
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
