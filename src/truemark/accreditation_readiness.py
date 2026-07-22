"""Accreditation readiness: expiry horizon and coverage gaps.

The scope register says what the laboratory may claim today.
Readiness asks the forward questions an assessor will ask:
which claims expire before the next assessment visit, and
where does the accredited range have holes a customer could
fall into? Both read the same scope rows the claim check
uses, judged on an explicit as-of day, so the answer the
quality manager rehearses with is the answer the register
would give on that day.
"""

import sqlite3
from datetime import date, timedelta
from decimal import Decimal
from itertools import pairwise
from statistics import median
from typing import NamedTuple

from truemark.accreditation import AccreditationScope, get_scope
from truemark.accreditation_assessments import list_assessments
from truemark.accreditation_checks import list_scopes
from truemark.branches import list_branches
from truemark.dates import parse_date
from truemark.errors import ValidationError
from truemark.store import Store
from truemark.validation import parse_decimal, require_text


class ExpiryRow(NamedTuple):
    scope_code: str
    parameter: str
    unit: str
    valid_to: date | None
    days_left: int | None
    bucket: str


def _bucket(days_left: int | None) -> str:
    if days_left is None:
        return "open-ended"
    if days_left < 0:
        return "expired"
    if days_left <= 90:
        return "within-90-days"
    if days_left <= 180:
        return "within-180-days"
    if days_left <= 365:
        return "within-a-year"
    return "beyond-a-year"


def expiry_horizon(store: Store, *, as_of: str, within_days: int | None = None) -> list[ExpiryRow]:
    """Active scopes by time left, soonest expiry first.

    Open-ended scopes sort last: they carry no expiry risk,
    but they stay on the list because an assessor asks why a
    claim has no end date. ``within_days`` narrows to the
    renewal window being planned; expired scopes always show,
    since an expired-but-active claim is the urgent row.
    """
    if within_days is not None and (isinstance(within_days, bool) or not 0 <= within_days <= 3650):
        raise ValidationError("within_days must be between 0 and 3650")
    day = parse_date("as_of", as_of)
    rows: list[ExpiryRow] = []
    for scope in list_scopes(store, status="active"):
        days_left = None if scope.valid_to is None else (scope.valid_to - day).days
        if within_days is not None and days_left is not None and days_left > within_days:
            continue
        if within_days is not None and days_left is None:
            continue
        rows.append(
            ExpiryRow(
                scope_code=scope.code,
                parameter=scope.parameter,
                unit=scope.unit,
                valid_to=scope.valid_to,
                days_left=days_left,
                bucket=_bucket(days_left),
            )
        )
    return sorted(rows, key=lambda row: (row.days_left is None, row.days_left or 0, row.scope_code))


class CoverageGap(NamedTuple):
    parameter: str
    unit: str
    gap_low: Decimal
    gap_high: Decimal
    width: Decimal


def coverage_gaps(
    store: Store, *, parameter: str, unit: str, range_low: str, range_high: str, as_of: str
) -> list[CoverageGap]:
    """Holes in accredited coverage over one requested interval.

    Active scopes valid on the as-of day are clipped to the
    interval and merged; whatever remains uncovered is a gap
    the laboratory must not claim across, however good the
    neighbouring CMC looks. Touching ranges leave no gap.
    """
    wanted_parameter = require_text("parameter", parameter, max_length=100)
    wanted_unit = require_text("unit", unit, max_length=32)
    low = parse_decimal("range_low", range_low)
    high = parse_decimal("range_high", range_high)
    if high <= low:
        raise ValidationError(f"range_high {high} must exceed range_low {low}")
    day = parse_date("as_of", as_of)
    clipped: list[tuple[Decimal, Decimal]] = []
    for scope in list_scopes(store, parameter=wanted_parameter, status="active"):
        if scope.unit != wanted_unit or not scope.is_valid_on(day):
            continue
        start = max(scope.range_low, low)
        end = min(scope.range_high, high)
        if start < end:
            clipped.append((start, end))
    gaps: list[CoverageGap] = []
    cursor = low
    for start, end in sorted(clipped):
        if start > cursor:
            gaps.append(CoverageGap(wanted_parameter, wanted_unit, cursor, start, start - cursor))
        cursor = max(cursor, end)
    if cursor < high:
        gaps.append(CoverageGap(wanted_parameter, wanted_unit, cursor, high, high - cursor))
    return gaps


class ParameterCoverage(NamedTuple):
    parameter: str
    unit: str
    active_scopes: int
    suspended_scopes: int
    withdrawn_scopes: int
    covered_low: Decimal | None
    covered_high: Decimal | None
    nearest_expiry: date | None


def parameter_coverage(store: Store, *, as_of: str) -> list[ParameterCoverage]:
    """One row per parameter/unit: how much claim is standing.

    Suspended and withdrawn scopes count beside the active
    ones because a parameter whose only scope was suspended
    last month is a different conversation from one that was
    never accredited. The covered span reads active scopes
    valid on the day only.
    """
    day = parse_date("as_of", as_of)
    groups: dict[tuple[str, str], list[AccreditationScope]] = {}
    for scope in list_scopes(store):
        groups.setdefault((scope.parameter, scope.unit), []).append(scope)
    rows: list[ParameterCoverage] = []
    for (parameter, unit), scopes in sorted(groups.items()):
        standing = [s for s in scopes if s.status == "active" and s.is_valid_on(day)]
        expiries = [s.valid_to for s in standing if s.valid_to is not None]
        rows.append(
            ParameterCoverage(
                parameter=parameter,
                unit=unit,
                active_scopes=sum(1 for s in scopes if s.status == "active"),
                suspended_scopes=sum(1 for s in scopes if s.status == "suspended"),
                withdrawn_scopes=sum(1 for s in scopes if s.status == "withdrawn"),
                covered_low=min((s.range_low for s in standing), default=None),
                covered_high=max((s.range_high for s in standing), default=None),
                nearest_expiry=min(expiries, default=None),
            )
        )
    return rows


class CmcPoint(NamedTuple):
    scope_code: str
    at_value: Decimal
    cmc: Decimal
    cmc_kind: str
    coverage_factor: Decimal


def cmc_profile(store: Store, scope_id: int) -> list[CmcPoint]:
    """The CMC a scope promises at its low, middle and high ends.

    A relative-ppm scope promises almost nothing near zero and
    a great deal at the top of its range; reading the three
    points side by side is how a reviewer spots a CMC table
    copied from a neighbouring range.
    """
    scope = get_scope(store, scope_id)
    middle = (scope.range_low + scope.range_high) / 2
    points = []
    for value in (scope.range_low, middle, scope.range_high):
        points.append(
            CmcPoint(
                scope_code=scope.code,
                at_value=value,
                cmc=scope.cmc_at(value),
                cmc_kind=scope.cmc_kind,
                coverage_factor=scope.coverage_factor,
            )
        )
    return points


class ScopeReadiness(NamedTuple):
    scope_code: str
    parameter: str
    status: str
    verdict: str
    reasons: str
    last_assessment_on: date | None
    last_outcome: str
    next_assessment_on: date | None
    assessment_overdue_days: int


def _readiness_reasons(
    scope: AccreditationScope, day: date, next_due: date | None, assessed: bool
) -> list[str]:
    reasons: list[str] = []
    if scope.status != "active":
        reasons.append(f"scope is {scope.status}")
    elif not scope.is_valid_on(day):
        reasons.append("scope is outside its validity window")
    if not assessed:
        reasons.append("never assessed")
    if next_due is not None and next_due < day:
        reasons.append(f"assessment overdue since {next_due}")
    if scope.valid_to is not None and 0 <= (scope.valid_to - day).days <= 180:
        reasons.append(f"validity ends {scope.valid_to}")
    if not scope.accrediting_body:
        reasons.append("no accrediting body recorded")
    if not scope.certificate_ref:
        reasons.append("no certificate reference recorded")
    return reasons


def readiness_scorecard(store: Store, *, as_of: str) -> list[ScopeReadiness]:
    """Every scope judged ready, at-risk or not-ready, with reasons.

    Not-ready means the claim cannot stand today: suspended,
    withdrawn, expired, or an assessment date already missed.
    At-risk means it stands but the next visit will probe it:
    never assessed, validity ending inside two quarters, or
    the paperwork fields an assessor reads first left blank.
    Worst verdict first, then soonest assessment due.
    """
    day = parse_date("as_of", as_of)
    latest_rows = store.query_all(
        "SELECT a.scope_id, a.assessed_on, a.outcome, a.next_assessment_on"
        " FROM scope_assessments a"
        " WHERE a.id = (SELECT MAX(b.id) FROM scope_assessments b"
        "               WHERE b.scope_id = a.scope_id"
        "                 AND b.assessed_on = (SELECT MAX(c.assessed_on)"
        "                                      FROM scope_assessments c"
        "                                      WHERE c.scope_id = a.scope_id))"
    )
    latest_by_scope = {int(row["scope_id"]): row for row in latest_rows}
    rows: list[ScopeReadiness] = []
    for scope in list_scopes(store):
        latest = latest_by_scope.get(scope.id)
        next_text = latest["next_assessment_on"] if latest else None
        next_due = date.fromisoformat(str(next_text)) if next_text else None
        reasons = _readiness_reasons(scope, day, next_due, latest is not None)
        blocking = scope.status != "active" or not scope.is_valid_on(day)
        missed = next_due is not None and next_due < day
        verdict = "not-ready" if blocking or missed else "at-risk" if reasons else "ready"
        rows.append(
            ScopeReadiness(
                scope_code=scope.code,
                parameter=scope.parameter,
                status=scope.status,
                verdict=verdict,
                reasons="; ".join(reasons),
                last_assessment_on=(
                    date.fromisoformat(str(latest["assessed_on"])) if latest else None
                ),
                last_outcome=str(latest["outcome"]) if latest else "",
                next_assessment_on=next_due,
                assessment_overdue_days=(day - next_due).days if missed and next_due else 0,
            )
        )
    rank = {"not-ready": 0, "at-risk": 1, "ready": 2}
    return sorted(
        rows,
        key=lambda row: (
            rank[row.verdict],
            row.next_assessment_on is None,
            row.next_assessment_on or day,
            row.scope_code,
        ),
    )


class ReadinessTotals(NamedTuple):
    as_of: date
    scopes: int
    ready: int
    at_risk: int
    not_ready: int
    assessments_overdue: int
    expiring_within_180_days: int


def readiness_totals(store: Store, *, as_of: str) -> ReadinessTotals:
    """Scorecard headline counts for the quality review."""
    day = parse_date("as_of", as_of)
    card = readiness_scorecard(store, as_of=as_of)
    horizon = expiry_horizon(store, as_of=as_of, within_days=180)
    return ReadinessTotals(
        as_of=day,
        scopes=len(card),
        ready=sum(1 for row in card if row.verdict == "ready"),
        at_risk=sum(1 for row in card if row.verdict == "at-risk"),
        not_ready=sum(1 for row in card if row.verdict == "not-ready"),
        assessments_overdue=sum(1 for row in card if row.assessment_overdue_days > 0),
        expiring_within_180_days=sum(
            1 for row in horizon if row.days_left is not None and row.days_left >= 0
        ),
    )


class BranchCoverage(NamedTuple):
    branch_code: str
    active_scopes: int
    suspended_scopes: int
    parameters: str
    nearest_expiry: date | None
    ready: int
    not_ready: int


def branch_coverage(store: Store, *, as_of: str) -> list[BranchCoverage]:
    """Standing claim per branch, unscoped claims shown as UNSCOPED.

    A scope with no branch claims everywhere or nowhere
    depending on who reads it; naming that row UNSCOPED
    forces the conversation instead of letting each branch
    assume another branch's claim covers its bench.
    """
    day = parse_date("as_of", as_of)
    branch_codes = {branch.id: branch.code for branch in list_branches(store)}
    verdicts = {row.scope_code: row.verdict for row in readiness_scorecard(store, as_of=as_of)}
    grouped: dict[str, list[AccreditationScope]] = {}
    for scope in list_scopes(store):
        code = branch_codes.get(scope.branch_id, "UNSCOPED") if scope.branch_id else "UNSCOPED"
        grouped.setdefault(code, []).append(scope)
    rows: list[BranchCoverage] = []
    for code, scopes in sorted(grouped.items()):
        standing = [s for s in scopes if s.status == "active" and s.is_valid_on(day)]
        expiries = [s.valid_to for s in standing if s.valid_to is not None]
        rows.append(
            BranchCoverage(
                branch_code=code,
                active_scopes=len(standing),
                suspended_scopes=sum(1 for s in scopes if s.status == "suspended"),
                parameters=", ".join(sorted({s.parameter for s in standing})),
                nearest_expiry=min(expiries, default=None),
                ready=sum(1 for s in scopes if verdicts.get(s.code) == "ready"),
                not_ready=sum(1 for s in scopes if verdicts.get(s.code) == "not-ready"),
            )
        )
    return sorted(rows, key=lambda row: (row.branch_code == "UNSCOPED", row.branch_code))


class BodyCoverage(NamedTuple):
    accrediting_body: str
    scopes: int
    active_scopes: int
    nearest_expiry: date | None
    certificate_refs: int


def body_coverage(store: Store, *, as_of: str) -> list[BodyCoverage]:
    """Claims grouped by accrediting body, blanks shown honestly.

    Renewal is negotiated per body, so expiry clustering by
    body is the calendar the quality manager actually plans
    against; scopes with no body recorded group under
    "(none recorded)" rather than vanishing.
    """
    day = parse_date("as_of", as_of)
    grouped: dict[str, list[AccreditationScope]] = {}
    for scope in list_scopes(store):
        grouped.setdefault(scope.accrediting_body or "(none recorded)", []).append(scope)
    rows: list[BodyCoverage] = []
    for body, scopes in sorted(grouped.items()):
        standing = [s for s in scopes if s.status == "active" and s.is_valid_on(day)]
        expiries = [s.valid_to for s in standing if s.valid_to is not None]
        rows.append(
            BodyCoverage(
                accrediting_body=body,
                scopes=len(scopes),
                active_scopes=len(standing),
                nearest_expiry=min(expiries, default=None),
                certificate_refs=sum(1 for s in scopes if s.certificate_ref),
            )
        )
    return rows


class AssessmentCadence(NamedTuple):
    scope_code: str
    assessments: int
    last_assessed_on: date | None
    next_assessment_on: date | None
    median_gap_days: float | None
    longest_gap_days: int | None
    state: str


def assessment_cadence(store: Store, *, as_of: str) -> list[AssessmentCadence]:
    """How regularly each scope is actually assessed.

    A scope assessed once, years ago, with no next date is a
    claim running on memory. Cadence reads the gaps between
    assessments, not just the latest date, so a scope that
    was regular and then stopped reads differently from one
    that was always sporadic.
    """
    day = parse_date("as_of", as_of)
    rows: list[AssessmentCadence] = []
    for scope in list_scopes(store):
        history = list_assessments(store, scope.id)
        assessed = [entry.assessed_on for entry in history]
        gaps = [(later - earlier).days for earlier, later in pairwise(assessed)]
        latest = history[-1] if history else None
        next_due = latest.next_assessment_on if latest else None
        if not history:
            state = "never assessed"
        elif next_due is not None and next_due < day:
            state = "overdue"
        elif next_due is None:
            state = "no next date recorded"
        elif (next_due - day).days <= 90:
            state = "due within 90 days"
        else:
            state = "scheduled"
        rows.append(
            AssessmentCadence(
                scope_code=scope.code,
                assessments=len(history),
                last_assessed_on=assessed[-1] if assessed else None,
                next_assessment_on=next_due,
                median_gap_days=float(median(gaps)) if gaps else None,
                longest_gap_days=max(gaps) if gaps else None,
                state=state,
            )
        )
    rank = {"overdue": 0, "never assessed": 1, "no next date recorded": 2}
    return sorted(rows, key=lambda row: (rank.get(row.state, 3), row.scope_code))


class RenewalTask(NamedTuple):
    scope_code: str
    task: str
    due_on: date
    days_left: int
    overdue: bool


def renewal_plan(store: Store, *, as_of: str, within_days: int = 365) -> list[RenewalTask]:
    """Dated renewal tasks for scopes expiring inside the window.

    Renewal fails by drift, not by decision: evidence pack,
    internal audit, application and assessment each need a
    date counted back from validity end, so the plan exists
    before the year it protects.
    """
    if not 30 <= within_days <= 1095:
        raise ValidationError("within_days must be between 30 and 1095")
    day = parse_date("as_of", as_of)
    offsets = (
        ("evidence pack assembled", 180),
        ("internal audit of scope complete", 150),
        ("renewal application submitted", 120),
        ("assessment visit held", 60),
        ("findings closed", 30),
    )
    tasks: list[RenewalTask] = []
    for row in expiry_horizon(store, as_of=as_of, within_days=within_days):
        if row.valid_to is None:
            continue
        for task, offset in offsets:
            due = row.valid_to - timedelta(days=offset)
            tasks.append(
                RenewalTask(
                    scope_code=row.scope_code,
                    task=task,
                    due_on=due,
                    days_left=(due - day).days,
                    overdue=due < day,
                )
            )
    return sorted(tasks, key=lambda task: (task.due_on, task.scope_code, task.task))


class OutcomeSummary(NamedTuple):
    outcome: str
    assessments: int
    scopes: int
    latest_on: date | None
    share_pct: float | None


def assessment_outcomes(store: Store) -> list[OutcomeSummary]:
    """Assessment outcomes across every scope, adverse first.

    A lab whose assessments mostly confirm is healthy; one
    collecting reductions and suspensions has a pattern the
    per-scope history hides. Share is over all assessments.
    """
    rows = store.query_all(
        "SELECT outcome, COUNT(*) AS n, COUNT(DISTINCT scope_id) AS scopes,"
        " MAX(assessed_on) AS latest FROM scope_assessments GROUP BY outcome"
    )
    total = sum(int(row["n"]) for row in rows)
    rank = {"suspended": 0, "reduced": 1, "extended": 2, "confirmed": 3}
    summaries = [
        OutcomeSummary(
            outcome=str(row["outcome"]),
            assessments=int(row["n"]),
            scopes=int(row["scopes"]),
            latest_on=date.fromisoformat(str(row["latest"])) if row["latest"] else None,
            share_pct=round(100.0 * int(row["n"]) / total, 1) if total else None,
        )
        for row in rows
    ]
    return sorted(summaries, key=lambda row: rank.get(row.outcome, 4))


class CertificateRow(NamedTuple):
    certificate_ref: str
    accrediting_body: str
    scopes: int
    parameters: str
    nearest_expiry: date | None
    suspended: int
    verdict: str


def certificate_register(store: Store, *, as_of: str) -> list[CertificateRow]:
    """Scopes grouped by the certificate that carries them.

    Renewal is negotiated per certificate, not per scope: one
    certificate expiring takes every scope printed on it.
    Scopes with no certificate reference are named, because
    an unreferenced claim cannot be shown to an assessor.
    """
    day = parse_date("as_of", as_of)
    groups: dict[str, list[AccreditationScope]] = {}
    for scope in list_scopes(store):
        groups.setdefault(scope.certificate_ref or "(no certificate ref)", []).append(scope)
    rows: list[CertificateRow] = []
    for ref, scopes in groups.items():
        expiries = [scope.valid_to for scope in scopes if scope.valid_to is not None]
        nearest = min(expiries) if expiries else None
        suspended = sum(1 for scope in scopes if scope.status == "suspended")
        if ref == "(no certificate ref)":
            verdict = "unreferenced claims"
        elif nearest is not None and nearest < day:
            verdict = "certificate expired"
        elif nearest is not None and (nearest - day).days <= 180:
            verdict = "renewal window open"
        elif suspended:
            verdict = "carries suspended scopes"
        else:
            verdict = "standing"
        rows.append(
            CertificateRow(
                certificate_ref=ref,
                accrediting_body=", ".join(
                    sorted({scope.accrediting_body for scope in scopes if scope.accrediting_body})
                )
                or "(none recorded)",
                scopes=len(scopes),
                parameters=", ".join(sorted({scope.parameter for scope in scopes})),
                nearest_expiry=nearest,
                suspended=suspended,
                verdict=verdict,
            )
        )
    rank = {"certificate expired": 0, "unreferenced claims": 1, "renewal window open": 2}
    return sorted(rows, key=lambda row: (rank.get(row.verdict, 3), row.certificate_ref))


class AssessorHistory(NamedTuple):
    assessor: str
    assessments: int
    scopes_seen: int
    adverse: int
    confirmed: int
    latest_on: date | None
    overdue_followups: int
    verdict: str


def assessor_history(store: Store, *, as_of: str) -> list[AssessorHistory]:
    """Who has assessed the lab, and how those visits landed.

    Assessment history is usually read per scope, which hides
    the assessor pattern: one assessor who keeps reducing
    scope, or whose follow-up dates keep passing unvisited,
    is a relationship the quality manager should manage
    before the next cycle rather than rediscover at it.
    Follow-ups count only the latest assessment per scope,
    so a superseded date is not held against anyone.
    """
    day = parse_date("as_of", as_of)
    rows = store.query_all(
        "SELECT assessor, scope_id, assessed_on, outcome, next_assessment_on"
        " FROM scope_assessments ORDER BY assessed_on, id"
    )
    latest: dict[int, sqlite3.Row] = {}
    for row in rows:
        latest[int(row["scope_id"])] = row
    overdue_by: dict[str, int] = {}
    for row in latest.values():
        due = row["next_assessment_on"]
        if due is not None and date.fromisoformat(str(due)) < day:
            name = str(row["assessor"])
            overdue_by[name] = overdue_by.get(name, 0) + 1
    grouped: dict[str, list[sqlite3.Row]] = {}
    for row in rows:
        grouped.setdefault(str(row["assessor"]), []).append(row)
    history: list[AssessorHistory] = []
    for assessor, visits in grouped.items():
        adverse = sum(1 for visit in visits if visit["outcome"] in ("reduced", "suspended"))
        confirmed = sum(1 for visit in visits if visit["outcome"] == "confirmed")
        overdue = overdue_by.get(assessor, 0)
        if adverse and adverse >= confirmed:
            verdict = "adverse pattern"
        elif overdue:
            verdict = "follow-ups overdue"
        elif adverse:
            verdict = "mostly confirming"
        else:
            verdict = "clean history"
        history.append(
            AssessorHistory(
                assessor=assessor,
                assessments=len(visits),
                scopes_seen=len({int(visit["scope_id"]) for visit in visits}),
                adverse=adverse,
                confirmed=confirmed,
                latest_on=max(date.fromisoformat(str(visit["assessed_on"])) for visit in visits),
                overdue_followups=overdue,
                verdict=verdict,
            )
        )
    return sorted(history, key=lambda row: (-row.adverse, -row.overdue_followups, row.assessor))


class ExpiryQuarter(NamedTuple):
    quarter: str
    scopes_expiring: int
    parameters: str
    cumulative_scopes: int
    cumulative_pct: float | None
    verdict: str


def validity_timeline(store: Store, *, as_of: str, quarters: int = 8) -> list[ExpiryQuarter]:
    """Scope expiries bucketed by calendar quarter ahead.

    The horizon list ranks individual scopes; the timeline
    shows clustering. Five scopes expiring in one quarter
    is one renewal negotiation and one assessment visit,
    while the same five spread over two years is routine.
    Expired scopes land in the first bucket, named as such
    by the verdict, because they are already late.
    """
    if quarters < 1 or quarters > 20:
        raise ValidationError("quarters must be between 1 and 20")
    day = parse_date("as_of", as_of)
    active = [scope for scope in list_scopes(store) if scope.status == "active"]
    dated = [(scope, scope.valid_to) for scope in active if scope.valid_to is not None]
    buckets: dict[tuple[int, int], list[AccreditationScope]] = {}
    for scope, valid_to in dated:
        key = (valid_to.year, (valid_to.month - 1) // 3 + 1)
        buckets.setdefault(key, []).append(scope)
    start_key = (day.year, (day.month - 1) // 3 + 1)
    rows: list[ExpiryQuarter] = []
    cumulative = 0
    year, quarter = start_key
    for _ in range(quarters):
        if (year, quarter) == start_key:
            expiring = [
                scope
                for (bucket_year, bucket_quarter), scopes in buckets.items()
                if (bucket_year, bucket_quarter) <= start_key
                for scope in scopes
            ]
        else:
            expiring = buckets.get((year, quarter), [])
        cumulative += len(expiring)
        expired_here = sum(
            1 for scope in expiring if scope.valid_to is not None and scope.valid_to < day
        )
        if expired_here:
            verdict = "carries expired scopes"
        elif len(expiring) >= 4:
            verdict = "renewal cluster"
        elif expiring:
            verdict = "routine renewal"
        else:
            verdict = "quiet quarter"
        rows.append(
            ExpiryQuarter(
                quarter=f"{year}-Q{quarter}",
                scopes_expiring=len(expiring),
                parameters=", ".join(sorted({scope.parameter for scope in expiring})),
                cumulative_scopes=cumulative,
                cumulative_pct=round(100.0 * cumulative / len(dated), 1) if dated else None,
                verdict=verdict,
            )
        )
        quarter += 1
        if quarter > 4:
            quarter = 1
            year += 1
    return rows


class ParameterDepth(NamedTuple):
    parameter: str
    unit: str
    active_scopes: int
    covered_width: Decimal
    widest_scope: str
    best_cmc: Decimal | None
    worst_cmc: Decimal | None
    verdict: str


def parameter_depth(store: Store, *, as_of: str) -> list[ParameterDepth]:
    """How deep each accredited parameter really is.

    Coverage counts scopes; depth weighs them. A parameter
    carried by one narrow scope with a poor CMC is a claim
    that survives only until a customer asks for the edge
    of the range, however green the coverage row looks.
    Only scopes standing on the as-of day count.
    """
    day = parse_date("as_of", as_of)
    grouped: dict[tuple[str, str], list[AccreditationScope]] = {}
    for scope in list_scopes(store):
        if scope.status != "active":
            continue
        if scope.valid_from > day:
            continue
        if scope.valid_to is not None and scope.valid_to < day:
            continue
        grouped.setdefault((scope.parameter, scope.unit), []).append(scope)
    rows: list[ParameterDepth] = []
    for (parameter, unit), scopes in grouped.items():
        widths = {scope.code: scope.range_high - scope.range_low for scope in scopes}
        absolute = [scope.cmc_value for scope in scopes if scope.cmc_kind == "absolute"]
        if len(scopes) == 1:
            verdict = "single point of failure"
        elif len(scopes) == 2:
            verdict = "thin bench"
        else:
            verdict = "layered coverage"
        rows.append(
            ParameterDepth(
                parameter=parameter,
                unit=unit,
                active_scopes=len(scopes),
                covered_width=sum(widths.values(), Decimal(0)),
                widest_scope=max(widths, key=lambda code: widths[code]),
                best_cmc=min(absolute) if absolute else None,
                worst_cmc=max(absolute) if absolute else None,
                verdict=verdict,
            )
        )
    return sorted(rows, key=lambda row: (row.active_scopes, row.parameter, row.unit))


class ClaimRisk(NamedTuple):
    scope_code: str
    parameter: str
    status: str
    risk_score: int
    drivers: str
    verdict: str


def claim_risk_register(store: Store, *, as_of: str, limit: int = 20) -> list[ClaimRisk]:
    """Every scope ranked by claim risk on one score.

    Scorecard verdicts group scopes; the register ranks
    them for the quality meeting agenda. Expiry pressure,
    overdue assessment, suspension and missing certificate
    evidence each add weight, and drivers name exactly
    which pressures apply so the score can be argued with.
    """
    if limit < 1 or limit > 200:
        raise ValidationError("limit must be between 1 and 200")
    day = parse_date("as_of", as_of)
    card = {row.scope_code: row for row in readiness_scorecard(store, as_of=as_of)}
    risks: list[ClaimRisk] = []
    for scope in list_scopes(store):
        drivers: list[str] = []
        score = 0
        if scope.status == "suspended":
            score += 50
            drivers.append("suspended")
        elif scope.status == "withdrawn":
            score += 10
            drivers.append("withdrawn")
        if scope.valid_to is not None:
            days_left = (scope.valid_to - day).days
            if days_left < 0:
                score += 40
                drivers.append("expired")
            elif days_left <= 90:
                score += 25
                drivers.append("expires within 90 days")
            elif days_left <= 365:
                score += 10
                drivers.append("expires within a year")
        row = card.get(scope.code)
        if row is not None and row.assessment_overdue_days:
            score += min(30, row.assessment_overdue_days // 10)
            drivers.append("assessment overdue")
        if row is not None and "never assessed" in row.reasons:
            score += 15
            drivers.append("never assessed")
        if not scope.certificate_ref:
            score += 10
            drivers.append("no certificate ref")
        if not scope.accrediting_body:
            score += 5
            drivers.append("no accrediting body")
        if score >= 60:
            verdict = "act before claiming"
        elif score >= 30:
            verdict = "watch closely"
        elif score > 0:
            verdict = "minor exposure"
        else:
            verdict = "clean claim"
        risks.append(
            ClaimRisk(
                scope_code=scope.code,
                parameter=scope.parameter,
                status=scope.status,
                risk_score=score,
                drivers=", ".join(drivers) or "none",
                verdict=verdict,
            )
        )
    risks.sort(key=lambda row: (-row.risk_score, row.scope_code))
    return risks[:limit]
