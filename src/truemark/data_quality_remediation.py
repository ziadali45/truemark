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
from truemark.data_quality_report import resolve_run, rule_effectiveness
from truemark.dates import parse_date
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


class SuppressionOutlook(NamedTuple):
    suppression_id: int
    rule_code: str
    entity_code: str
    suppressed_on: str
    until_on: str
    days_left: int
    state: str
    reason: str


def suppression_outlook(
    store: Store, *, as_of: str, within_days: int = 30
) -> list[SuppressionOutlook]:
    """Suppressions expiring soon or already expired unlifted.

    An expired suppression that nobody lifted is not a
    problem by itself — evaluation measures the entity again
    — but it is evidence the known defect was never confirmed
    fixed, which is exactly what the next run will test.
    """
    if isinstance(within_days, bool) or not 0 <= within_days <= 365:
        raise ValidationError("within_days must be between 0 and 365")
    day = parse_date("as_of", as_of)
    rows = store.query_all(
        "SELECT s.id, r.code AS rule_code, s.entity_code, s.suppressed_on,"
        " s.until_on, s.reason"
        " FROM data_quality_suppressions s"
        " JOIN data_quality_rules r ON r.id = s.rule_id"
        " WHERE s.lifted_on IS NULL ORDER BY s.until_on, s.id"
    )
    outlook: list[SuppressionOutlook] = []
    for row in rows:
        until = parse_date("until_on", str(row["until_on"]))
        days_left = (until - day).days
        if days_left > within_days:
            continue
        outlook.append(
            SuppressionOutlook(
                suppression_id=int(row["id"]),
                rule_code=str(row["rule_code"]),
                entity_code=str(row["entity_code"]),
                suppressed_on=str(row["suppressed_on"]),
                until_on=str(row["until_on"]),
                days_left=days_left,
                state="expired-unlifted" if days_left < 0 else "expiring",
                reason=str(row["reason"]),
            )
        )
    return outlook


class RuleSuppressions(NamedTuple):
    rule_code: str
    active: int
    lifted: int
    expired_unlifted: int
    longest_days: int


def suppressions_by_rule(store: Store, *, as_of: str) -> list[RuleSuppressions]:
    """Suppression load per rule: which checks get stepped over.

    A rule carrying many long suppressions is measuring a
    defect the organisation has decided to live with; that
    decision belongs in the rule's severity or threshold,
    not in a growing pile of exceptions.
    """
    day = parse_date("as_of", as_of)
    rows = store.query_all(
        "SELECT r.code AS rule_code, s.suppressed_on, s.until_on, s.lifted_on"
        " FROM data_quality_suppressions s"
        " JOIN data_quality_rules r ON r.id = s.rule_id"
    )
    grouped: dict[str, list[tuple[str, str, str | None]]] = {}
    for row in rows:
        lifted = None if row["lifted_on"] is None else str(row["lifted_on"])
        entry = (str(row["suppressed_on"]), str(row["until_on"]), lifted)
        grouped.setdefault(str(row["rule_code"]), []).append(entry)
    result: list[RuleSuppressions] = []
    for rule_code, entries in sorted(grouped.items()):
        active = 0
        lifted_count = 0
        expired = 0
        longest = 0
        for suppressed_on, until_on, lifted_on in entries:
            start = parse_date("suppressed_on", suppressed_on)
            until = parse_date("until_on", until_on)
            longest = max(longest, (until - start).days)
            if lifted_on is not None:
                lifted_count += 1
            elif until < day:
                expired += 1
            elif start <= day:
                active += 1
        result.append(
            RuleSuppressions(
                rule_code=rule_code,
                active=active,
                lifted=lifted_count,
                expired_unlifted=expired,
                longest_days=longest,
            )
        )
    return sorted(result, key=lambda row: (-row.active, -row.expired_unlifted, row.rule_code))


class RuleTuningAdvice(NamedTuple):
    rule_code: str
    severity: str
    findings: int
    waived_pct: float | None
    open_findings: int
    active_suppressions: int
    advice: str
    reason: str


def rule_tuning_advice(store: Store, *, as_of: str) -> list[RuleTuningAdvice]:
    """Per-rule verdict: keep, retune, escalate or retire.

    A rule mostly waived is measuring the wrong thing; a rule
    with critical findings still open is not a tuning problem
    at all. Advice reads effectiveness and suppression load
    together, because either alone misleads.
    """
    suppressions = {row.rule_code: row for row in suppressions_by_rule(store, as_of=as_of)}
    advice_rows: list[RuleTuningAdvice] = []
    for row in rule_effectiveness(store):
        waived_pct = round(100.0 * row.waived / row.findings, 1) if row.findings else None
        active_suppressions = (
            suppressions[row.rule_code].active if row.rule_code in suppressions else 0
        )
        if row.severity == "critical" and row.open_findings:
            advice = "escalate"
            reason = "critical findings still open; fix data before tuning the rule"
        elif waived_pct is not None and waived_pct >= 50 and row.findings >= 4:
            advice = "retune"
            reason = "most findings waived; severity or threshold measures the wrong thing"
        elif row.findings == 0 and row.runs == 0:
            advice = "review"
            reason = "rule has never fired in an evaluated run"
        elif active_suppressions >= 5:
            advice = "retune"
            reason = "many active suppressions; the exception pile is the policy now"
        elif row.open_findings >= 10:
            advice = "escalate"
            reason = "open findings accumulating faster than remediation"
        else:
            advice = "keep"
            reason = "yield and closure look proportionate"
        advice_rows.append(
            RuleTuningAdvice(
                rule_code=row.rule_code,
                severity=row.severity,
                findings=row.findings,
                waived_pct=waived_pct,
                open_findings=row.open_findings,
                active_suppressions=active_suppressions,
                advice=advice,
                reason=reason,
            )
        )
    rank = {"escalate": 0, "retune": 1, "review": 2, "keep": 3}
    return sorted(advice_rows, key=lambda row: (rank[row.advice], row.rule_code))


class SlaRow(NamedTuple):
    severity: str
    target_days: int
    open_findings: int
    within_target: int
    breached: int
    oldest_days: int | None
    breach_pct: float | None


_SLA_TARGETS = {"critical": 7, "high": 14, "medium": 30, "low": 90}


def remediation_sla(store: Store, *, as_of: str) -> list[SlaRow]:
    """Open findings judged against severity response targets.

    The queue orders work; the SLA report judges the system.
    A severity whose findings mostly breach is understaffed
    or over-generated, and either answer is a management
    decision, not another reminder.
    """
    parse_date("as_of", as_of)
    rows = store.query_all(
        "SELECT severity, age_days FROM data_quality_findings"
        " WHERE status IN ('open', 'acknowledged')"
    )
    by_severity: dict[str, list[int]] = {name: [] for name in _SLA_TARGETS}
    for row in rows:
        age = 0 if row["age_days"] is None else int(row["age_days"])
        by_severity.setdefault(str(row["severity"]), []).append(age)
    result: list[SlaRow] = []
    for severity, target in _SLA_TARGETS.items():
        ages = by_severity.get(severity, [])
        breached = sum(1 for age in ages if age > target)
        result.append(
            SlaRow(
                severity=severity,
                target_days=target,
                open_findings=len(ages),
                within_target=len(ages) - breached,
                breached=breached,
                oldest_days=max(ages) if ages else None,
                breach_pct=round(100.0 * breached / len(ages), 1) if ages else None,
            )
        )
    return result


class EntityOffender(NamedTuple):
    entity_kind: str
    entity_code: str
    findings: int
    open_findings: int
    rules_tripped: int
    worst_severity: str
    verdict: str


def entity_offenders(store: Store, *, limit: int = 20) -> list[EntityOffender]:
    """Entities tripping the most rules, worst first.

    Recurring findings group by rule; offenders group by the
    record itself. A customer or instrument tripping five
    rules is one broken record, not five separate problems,
    and fixing it once clears the pile.
    """
    if not 1 <= limit <= 200:
        raise ValidationError("limit must be between 1 and 200")
    rows = store.query_all(
        "SELECT entity_kind, entity_code, COUNT(*) AS findings,"
        " SUM(status IN ('open', 'acknowledged')) AS open_findings,"
        " COUNT(DISTINCT rule_id) AS rules_tripped,"
        " MAX(CASE severity WHEN 'critical' THEN 4 WHEN 'high' THEN 3"
        " WHEN 'medium' THEN 2 ELSE 1 END) AS worst"
        " FROM data_quality_findings GROUP BY entity_kind, entity_code"
        " ORDER BY open_findings DESC, findings DESC, entity_code LIMIT ?",
        (limit,),
    )
    names = {4: "critical", 3: "high", 2: "medium", 1: "low"}
    offenders: list[EntityOffender] = []
    for row in rows:
        open_findings = int(row["open_findings"] or 0)
        rules = int(row["rules_tripped"])
        if open_findings and rules >= 3:
            verdict = "fix the record once"
        elif open_findings:
            verdict = "open findings to clear"
        else:
            verdict = "history only"
        offenders.append(
            EntityOffender(
                entity_kind=str(row["entity_kind"]),
                entity_code=str(row["entity_code"]),
                findings=int(row["findings"]),
                open_findings=open_findings,
                rules_tripped=rules,
                worst_severity=names.get(int(row["worst"] or 1), "low"),
                verdict=verdict,
            )
        )
    return offenders


class RunComparison(NamedTuple):
    run_id: int
    evaluated_on: str
    findings: int
    open_findings: int
    critical: int
    delta_findings: int | None
    verdict: str


def run_trend(store: Store, *, limit: int = 10) -> list[RunComparison]:
    """Recent evaluation runs with finding deltas between them.

    One run is a snapshot; the trend says whether the data is
    getting cleaner or the rules are finding more because
    there is more to find. Deltas are against the previous
    run in the list, oldest first.
    """
    if not 1 <= limit <= 50:
        raise ValidationError("limit must be between 1 and 50")
    rows = store.query_all(
        "SELECT r.id, r.as_of AS evaluated_on, COUNT(f.id) AS findings,"
        " SUM(f.status IN ('open', 'acknowledged')) AS open_findings,"
        " SUM(f.severity = 'critical') AS critical"
        " FROM data_quality_runs r LEFT JOIN data_quality_findings f ON f.run_id = r.id"
        " GROUP BY r.id ORDER BY r.as_of DESC, r.id DESC LIMIT ?",
        (limit,),
    )
    trend: list[RunComparison] = []
    previous: int | None = None
    for row in reversed(rows):
        findings = int(row["findings"])
        delta = findings - previous if previous is not None else None
        if delta is None:
            verdict = "baseline"
        elif delta < 0:
            verdict = "cleaner than previous run"
        elif delta > 0:
            verdict = "more findings than previous run"
        else:
            verdict = "unchanged"
        trend.append(
            RunComparison(
                run_id=int(row["id"]),
                evaluated_on=str(row["evaluated_on"]),
                findings=findings,
                open_findings=int(row["open_findings"] or 0),
                critical=int(row["critical"] or 0),
                delta_findings=delta,
                verdict=verdict,
            )
        )
        previous = findings
    return trend


class ResolverRow(NamedTuple):
    resolver: str
    claimed: int
    resolved: int
    waived: int
    waived_pct: float | None
    oldest_claim_age_days: int | None
    verdict: str


def resolver_workload(store: Store) -> list[ResolverRow]:
    """Who is carrying remediation, and how they close it.

    The queue shows findings; this shows people. A resolver
    waiving most of what they touch is making policy one
    finding at a time, and a claim ageing untouched is a
    queue that only looks owned. Unclaimed findings are
    named as their own row so the gap cannot hide.
    """
    rows = store.query_all(
        "SELECT CASE WHEN status = 'open' THEN '(unclaimed)'"
        " WHEN resolved_by = '' THEN '(unnamed)' ELSE resolved_by END AS resolver,"
        " SUM(status = 'acknowledged') AS claimed,"
        " SUM(status = 'resolved') AS resolved,"
        " SUM(status = 'waived') AS waived,"
        " MAX(CASE WHEN status = 'acknowledged' THEN age_days END) AS oldest_claim"
        " FROM data_quality_findings GROUP BY resolver"
    )
    workload: list[ResolverRow] = []
    for row in rows:
        claimed = int(row["claimed"] or 0)
        resolved = int(row["resolved"] or 0)
        waived = int(row["waived"] or 0)
        closed = resolved + waived
        waived_pct = round(100.0 * waived / closed, 1) if closed else None
        oldest = row["oldest_claim"]
        if str(row["resolver"]) == "(unclaimed)":
            verdict = "needs an owner"
        elif waived_pct is not None and waived_pct >= 50 and closed >= 3:
            verdict = "waiving more than fixing"
        elif oldest is not None and int(oldest) > 90:
            verdict = "claims ageing untouched"
        elif claimed:
            verdict = "carrying live claims"
        else:
            verdict = "closes what they touch"
        workload.append(
            ResolverRow(
                resolver=str(row["resolver"]),
                claimed=claimed,
                resolved=resolved,
                waived=waived,
                waived_pct=waived_pct,
                oldest_claim_age_days=int(oldest) if oldest is not None else None,
                verdict=verdict,
            )
        )
    return sorted(workload, key=lambda row: (-row.claimed, -row.resolved, row.resolver))


class ClosureWeek(NamedTuple):
    week_start: str
    resolved: int
    waived: int
    closed: int
    waived_pct: float | None
    verdict: str


def closure_velocity(store: Store, *, weeks: int = 8) -> list[ClosureWeek]:
    """Findings closed per week, resolved beside waived.

    A queue can shrink two ways: fixing data or accepting
    it. Weekly velocity separates the two, so a good month
    built on waivers reads differently from a good month
    built on fixes. Weeks are ISO weeks of the closure
    date, newest last, gaps omitted rather than invented.
    """
    if weeks < 1 or weeks > 52:
        raise ValidationError("weeks must be between 1 and 52")
    rows = store.query_all(
        "SELECT strftime('%Y-%m-%d', resolved_on, 'weekday 1', '-7 days') AS week_start,"
        " SUM(status = 'resolved') AS resolved, SUM(status = 'waived') AS waived"
        " FROM data_quality_findings WHERE resolved_on IS NOT NULL"
        " GROUP BY week_start ORDER BY week_start DESC LIMIT ?",
        (weeks,),
    )
    velocity: list[ClosureWeek] = []
    for row in reversed(rows):
        resolved = int(row["resolved"] or 0)
        waived = int(row["waived"] or 0)
        closed = resolved + waived
        waived_pct = round(100.0 * waived / closed, 1) if closed else None
        if closed == 0:
            verdict = "nothing closed"
        elif waived_pct is not None and waived_pct >= 50:
            verdict = "closing by acceptance"
        elif closed >= 10:
            verdict = "strong fixing week"
        else:
            verdict = "steady fixing"
        velocity.append(
            ClosureWeek(
                week_start=str(row["week_start"]),
                resolved=resolved,
                waived=waived,
                closed=closed,
                waived_pct=waived_pct,
                verdict=verdict,
            )
        )
    return velocity


class RuleAgeRow(NamedTuple):
    rule_code: str
    severity: str
    open_findings: int
    median_age_days: float | None
    oldest_age_days: int | None
    unknown_age: int
    verdict: str


def rule_age_profile(store: Store) -> list[RuleAgeRow]:
    """Open finding age per rule, oldest median first.

    Ageing buckets band the whole queue; this names the
    rule whose findings rot. A rule whose open findings
    are all ancient is either unfixable as written or
    nobody owns it, and the median separates that from
    one fresh outlier dragging an average.
    """
    rows = store.query_all(
        "SELECT r.code AS rule_code, f.severity, f.age_days"
        " FROM data_quality_findings f"
        " JOIN data_quality_rules r ON r.id = f.rule_id"
        " WHERE f.status IN ('open', 'acknowledged')"
    )
    grouped: dict[tuple[str, str], list[int | None]] = {}
    for row in rows:
        key = (str(row["rule_code"]), str(row["severity"]))
        age = row["age_days"]
        grouped.setdefault(key, []).append(int(age) if age is not None else None)
    profile: list[RuleAgeRow] = []
    for (rule_code, severity), ages in grouped.items():
        known = sorted(age for age in ages if age is not None)
        median_age = None
        if known:
            middle = len(known) // 2
            if len(known) % 2:
                median_age = float(known[middle])
            else:
                median_age = (known[middle - 1] + known[middle]) / 2
        if median_age is not None and median_age > 90:
            verdict = "findings rot under this rule"
        elif median_age is not None and median_age > 30:
            verdict = "ageing faster than it clears"
        elif not known:
            verdict = "age unknown, check the rule"
        else:
            verdict = "clearing at a sane pace"
        profile.append(
            RuleAgeRow(
                rule_code=rule_code,
                severity=severity,
                open_findings=len(ages),
                median_age_days=median_age,
                oldest_age_days=max(known) if known else None,
                unknown_age=len(ages) - len(known),
                verdict=verdict,
            )
        )
    return sorted(profile, key=lambda row: (-(row.median_age_days or -1), row.rule_code))


class SeverityMix(NamedTuple):
    severity: str
    findings: int
    open_findings: int
    resolved: int
    waived: int
    open_pct: float | None
    verdict: str


def severity_mix(store: Store) -> list[SeverityMix]:
    """Finding mix by severity, worst first.

    Counts alone flatter: a register of low findings looks
    busy and a register of criticals looks small. The mix
    shows what share of each severity is still open, so
    critical work hiding inside a healthy-looking total
    is visible in one row.
    """
    rows = store.query_all(
        "SELECT severity, COUNT(*) AS findings,"
        " SUM(status IN ('open', 'acknowledged')) AS open_findings,"
        " SUM(status = 'resolved') AS resolved, SUM(status = 'waived') AS waived"
        " FROM data_quality_findings GROUP BY severity"
    )
    by_severity = {str(row["severity"]): row for row in rows}
    mix: list[SeverityMix] = []
    for severity in ("critical", "high", "medium", "low"):
        row = by_severity.get(severity)
        findings = int(row["findings"]) if row is not None else 0
        open_findings = int(row["open_findings"] or 0) if row is not None else 0
        resolved = int(row["resolved"] or 0) if row is not None else 0
        waived = int(row["waived"] or 0) if row is not None else 0
        open_pct = round(100.0 * open_findings / findings, 1) if findings else None
        if severity in ("critical", "high") and open_findings:
            verdict = "serious work still open"
        elif open_pct is not None and open_pct >= 75 and findings >= 4:
            verdict = "mostly untouched"
        elif findings == 0:
            verdict = "none recorded"
        elif open_findings == 0:
            verdict = "fully worked"
        else:
            verdict = "being worked"
        mix.append(
            SeverityMix(
                severity=severity,
                findings=findings,
                open_findings=open_findings,
                resolved=resolved,
                waived=waived,
                open_pct=open_pct,
                verdict=verdict,
            )
        )
    return mix
