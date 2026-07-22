"""Data-quality workload: who closes findings, and how fast.

The remediation queue orders findings; this module judges
the people and the pace. A resolver waiving most of what
they touch is making policy one finding at a time, and a
week that closes by acceptance is not a fixing week, so
both are measured apart from the queue itself.
"""

from typing import NamedTuple

from truemark.dates import parse_date
from truemark.errors import ValidationError
from truemark.store import Store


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
