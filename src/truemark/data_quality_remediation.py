"""Data-quality remediation: the working queue over findings.

Evaluation raises findings; remediation is the daily work of
clearing them in an order a quality manager can defend.
Severity alone is not that order — a critical finding raised
yesterday and a high finding ageing for a quarter are
different urgencies — so the queue scores both, and the bulk
actions claim or close a filtered slice in one audited pass
instead of forty identical clicks.
"""

from typing import NamedTuple

from truemark.data_quality import SEVERITIES
from truemark.data_quality_findings import acknowledge_finding, resolve_finding
from truemark.data_quality_report import resolve_run
from truemark.errors import ValidationError
from truemark.store import Store
from truemark.validation import require_choice

SEVERITY_WEIGHT = {"critical": 100, "high": 60, "medium": 30, "low": 10}
OPEN_STATUSES = ("open", "acknowledged")


class QueueRow(NamedTuple):
    finding_id: int
    rule_code: str
    entity_kind: str
    entity_code: str
    severity: str
    status: str
    age_days: int | None
    priority_score: int
    detail: str


def priority_score(severity: str, age_days: int | None, status: str) -> int:
    """Severity weight plus ageing, claimed work slightly ahead.

    Age contributes one point per week, capped at fifty, so a
    low finding can eventually outrank a fresh medium but
    never a fresh critical. Acknowledged findings score five
    ahead of identical open ones: somebody has started, and
    finishing started work beats starting more.
    """
    weight = SEVERITY_WEIGHT[require_choice("severity", severity, SEVERITIES)]
    ageing = min(50, max(0, (age_days or 0) // 7))
    claimed = 5 if status == "acknowledged" else 0
    return weight + ageing + claimed


def remediation_queue(
    store: Store,
    *,
    run_id: int | None = None,
    severity: str | None = None,
    entity_kind: str | None = None,
    limit: int = 50,
) -> list[QueueRow]:
    """Open findings of one run, highest priority first."""
    if isinstance(limit, bool) or not 1 <= limit <= 500:
        raise ValidationError("limit must be between 1 and 500")
    level = require_choice("severity", severity, SEVERITIES) if severity else None
    run = resolve_run(store, run_id)
    rows = store.query_all(
        "SELECT f.id, r.code AS rule_code, f.entity_kind, f.entity_code,"
        " f.severity, f.status, f.age_days, f.detail"
        " FROM data_quality_findings f"
        " JOIN data_quality_rules r ON r.id = f.rule_id"
        " WHERE f.run_id = ? AND f.status IN ('open', 'acknowledged')"
        " AND (? IS NULL OR f.severity = ?)"
        " AND (? IS NULL OR f.entity_kind = ?)",
        (run.id, level, level, entity_kind, entity_kind),
    )
    queue = [
        QueueRow(
            finding_id=int(row["id"]),
            rule_code=str(row["rule_code"]),
            entity_kind=str(row["entity_kind"]),
            entity_code=str(row["entity_code"]),
            severity=str(row["severity"]),
            status=str(row["status"]),
            age_days=None if row["age_days"] is None else int(row["age_days"]),
            priority_score=priority_score(
                str(row["severity"]),
                None if row["age_days"] is None else int(row["age_days"]),
                str(row["status"]),
            ),
            detail=str(row["detail"]),
        )
        for row in rows
    ]
    queue.sort(key=lambda row: (-row.priority_score, row.entity_kind, row.entity_code))
    return queue[:limit]


class QueueSummary(NamedTuple):
    run_id: int
    open_findings: int
    acknowledged: int
    critical_open: int
    aged_over_90_days: int
    top_entity_kind: str
    top_rule_code: str


def queue_summary(store: Store, *, run_id: int | None = None) -> QueueSummary:
    """Headline shape of the remediation queue for one run."""
    run = resolve_run(store, run_id)
    queue = remediation_queue(store, run_id=run.id, limit=500)
    by_entity: dict[str, int] = {}
    by_rule: dict[str, int] = {}
    for row in queue:
        by_entity[row.entity_kind] = by_entity.get(row.entity_kind, 0) + 1
        by_rule[row.rule_code] = by_rule.get(row.rule_code, 0) + 1

    def top(counts: dict[str, int]) -> str:
        return max(sorted(counts), key=lambda key: counts[key]) if counts else ""

    return QueueSummary(
        run_id=run.id,
        open_findings=sum(1 for row in queue if row.status == "open"),
        acknowledged=sum(1 for row in queue if row.status == "acknowledged"),
        critical_open=sum(1 for row in queue if row.severity == "critical"),
        aged_over_90_days=sum(1 for row in queue if (row.age_days or 0) > 90),
        top_entity_kind=top(by_entity),
        top_rule_code=top(by_rule),
    )


class BulkOutcome(NamedTuple):
    run_id: int
    action: str
    considered: int
    changed: int
    skipped: int
    finding_ids: str


def bulk_transition(
    store: Store,
    *,
    actor: str,
    action: str,
    note: str,
    run_id: int | None = None,
    severity: str | None = None,
    entity_kind: str | None = None,
    on: str | None = None,
    limit: int = 50,
) -> BulkOutcome:
    """Claim or close a filtered queue slice, one audit per finding.

    Each finding goes through the same transition guard as the
    single-finding leaves, so a bulk resolve cannot close what
    a single resolve would refuse; already-claimed findings
    are skipped and counted, never silently re-claimed. Waiving
    in bulk is deliberately not offered: accepting a defect is
    a per-finding decision with its own reason.
    """
    transitions = {
        "acknowledged": acknowledge_finding,
        "resolved": resolve_finding,
    }
    if action not in transitions:
        raise ValidationError(f"bulk action must be acknowledged or resolved, got {action!r}")
    run = resolve_run(store, run_id)
    queue = remediation_queue(
        store, run_id=run.id, severity=severity, entity_kind=entity_kind, limit=limit
    )
    changed: list[int] = []
    skipped = 0
    for row in queue:
        if action == "acknowledged" and row.status == "acknowledged":
            skipped += 1
            continue
        transitions[action](store, actor=actor, finding_id=row.finding_id, on=on, note=note)
        changed.append(row.finding_id)
    return BulkOutcome(
        run_id=run.id,
        action=action,
        considered=len(queue),
        changed=len(changed),
        skipped=skipped,
        finding_ids=",".join(str(finding_id) for finding_id in changed),
    )


class RecurringFinding(NamedTuple):
    rule_code: str
    entity_kind: str
    entity_code: str
    runs_seen: int
    still_open: int
    first_run_id: int
    latest_run_id: int


def recurring_findings(
    store: Store, *, min_runs: int = 2, limit: int = 50
) -> list[RecurringFinding]:
    """Same rule, same entity, run after run: the fix is not landing.

    A finding resolved in one run and raised again in the
    next is a process defect wearing a data defect's clothes;
    still-open counts only the latest run's slice so history
    does not inflate the present queue.
    """
    if isinstance(min_runs, bool) or not 2 <= min_runs <= 100:
        raise ValidationError("min_runs must be between 2 and 100")
    if isinstance(limit, bool) or not 1 <= limit <= 500:
        raise ValidationError("limit must be between 1 and 500")
    rows = store.query_all(
        "SELECT r.code AS rule_code, f.entity_kind, f.entity_code,"
        " COUNT(DISTINCT f.run_id) AS runs_seen,"
        " MIN(f.run_id) AS first_run, MAX(f.run_id) AS latest_run,"
        " SUM(f.status IN ('open', 'acknowledged')"
        "     AND f.run_id = (SELECT MAX(id) FROM data_quality_runs)) AS still_open"
        " FROM data_quality_findings f"
        " JOIN data_quality_rules r ON r.id = f.rule_id"
        " GROUP BY r.code, f.entity_kind, f.entity_code"
        " HAVING COUNT(DISTINCT f.run_id) >= ?"
        " ORDER BY runs_seen DESC, r.code, f.entity_code LIMIT ?",
        (min_runs, limit),
    )
    return [
        RecurringFinding(
            rule_code=str(row["rule_code"]),
            entity_kind=str(row["entity_kind"]),
            entity_code=str(row["entity_code"]),
            runs_seen=int(row["runs_seen"]),
            still_open=int(row["still_open"] or 0),
            first_run_id=int(row["first_run"]),
            latest_run_id=int(row["latest_run"]),
        )
        for row in rows
    ]


class AgeingBucket(NamedTuple):
    bucket: str
    findings: int
    critical: int
    high: int


def ageing_buckets(store: Store, *, run_id: int | None = None) -> list[AgeingBucket]:
    """Open findings by age band, worst severities broken out.

    The 90-plus band is the one that embarrasses in an audit:
    a defect known for a quarter and still open was, in
    effect, accepted without the waiver paperwork.
    """
    run = resolve_run(store, run_id)
    bands = (
        ("0-30 days", 0, 30),
        ("31-90 days", 31, 90),
        ("91-180 days", 91, 180),
        ("over 180 days", 181, None),
        ("age unknown", None, None),
    )
    rows = store.query_all(
        "SELECT age_days, severity FROM data_quality_findings"
        " WHERE run_id = ? AND status IN ('open', 'acknowledged')",
        (run.id,),
    )
    result: list[AgeingBucket] = []
    for label, low, high in bands:
        in_band = []
        for row in rows:
            age = row["age_days"]
            if label == "age unknown":
                matched = age is None
            elif age is None:
                matched = False
            else:
                matched = int(age) >= (low or 0) and (high is None or int(age) <= high)
            if matched:
                in_band.append(str(row["severity"]))
        result.append(
            AgeingBucket(
                bucket=label,
                findings=len(in_band),
                critical=in_band.count("critical"),
                high=in_band.count("high"),
            )
        )
    return result
