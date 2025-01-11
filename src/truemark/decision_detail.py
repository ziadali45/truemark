"""Per-point decision margins and measurement risk.

For each recorded reading this exposes the numbers behind the
pass/fail/indeterminate verdict: distance to the nearer limit,
that margin as a percentage of the tolerance span, the
tolerance-to-uncertainty ratio (TUR), and a plain risk class.
Reviewers use it to spot borderline points before issuing.
"""

from decimal import Decimal
from typing import NamedTuple

from truemark.decisions import DecisionRule, decide_point
from truemark.jobs import get_job
from truemark.measurements import list_points
from truemark.specs import Decision
from truemark.store import Store


class PointMargin(NamedTuple):
    label: str
    phase: str
    decision: str
    measured: Decimal
    error: Decimal
    lower_limit: Decimal
    upper_limit: Decimal
    margin: Decimal
    margin_pct: float
    tur: float | None
    risk: str


def _risk(decision: Decision, margin_pct: float, tur: float | None) -> str:
    if decision is Decision.FAIL:
        return "failed"
    if decision is Decision.INDETERMINATE:
        return "indeterminate"
    if margin_pct < 10 or (tur is not None and tur < 4):
        return "borderline"
    if margin_pct < 25:
        return "watch"
    return "comfortable"


def job_margins(store: Store, job_id: int) -> list[PointMargin]:
    job = get_job(store, job_id)
    rule = DecisionRule(job.decision_rule)
    rows: list[PointMargin] = []
    for point in list_points(store, job_id):
        span = point.tolerance_plus + point.tolerance_minus
        tur = float(span / (2 * point.uncertainty)) if point.uncertainty > 0 else None
        for phase in ("as_found", "as_left"):
            outcome = decide_point(point, phase=phase, rule=rule)
            if outcome is None:
                continue
            measured = point.as_found if phase == "as_found" else point.as_left
            if measured is None:  # decide_point already filtered; defensive
                continue
            margin_pct = float(outcome.margin / span * 100) if span > 0 else 0.0
            rows.append(
                PointMargin(
                    label=point.label,
                    phase=phase,
                    decision=outcome.decision.value,
                    measured=measured,
                    error=outcome.error,
                    lower_limit=outcome.lower_limit,
                    upper_limit=outcome.upper_limit,
                    margin=outcome.margin,
                    margin_pct=round(margin_pct, 2),
                    tur=round(tur, 2) if tur is not None else None,
                    risk=_risk(outcome.decision, margin_pct, tur),
                )
            )
    return rows


class RiskSummary(NamedTuple):
    job_code: str
    decision_rule: str
    points: int
    comfortable: int
    watch: int
    borderline: int
    indeterminate: int
    failed: int
    worst_margin_pct: float | None


def job_risk_summary(store: Store, job_id: int) -> RiskSummary:
    job = get_job(store, job_id)
    rows = job_margins(store, job_id)
    counts = {name: 0 for name in ("comfortable", "watch", "borderline", "indeterminate", "failed")}
    for row in rows:
        counts[row.risk] += 1
    return RiskSummary(
        job_code=job.code,
        decision_rule=job.decision_rule,
        points=len(rows),
        comfortable=counts["comfortable"],
        watch=counts["watch"],
        borderline=counts["borderline"],
        indeterminate=counts["indeterminate"],
        failed=counts["failed"],
        worst_margin_pct=min((row.margin_pct for row in rows), default=None),
    )
