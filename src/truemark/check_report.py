"""Due lists, drift trends and compliance for intermediate checks.

The due list answers "what must be checked now": every active plan
whose due date (one interval after its last pass, or after the
plan start when it has never passed) falls inside the look-ahead
window, plus every quarantined target regardless of dates. The
trend report answers "is it drifting": per plan, the deviation
history summarised as first-to-last drift, mean and worst absolute
deviation, trailing consecutive failures and the pass compliance
rate. Both read only; recording lives in check_results.
"""

from datetime import date, timedelta
from decimal import Decimal
from typing import NamedTuple

from truemark.check_plans import list_plans, next_due, target_label
from truemark.check_results import is_quarantined, last_pass_on, list_results
from truemark.errors import ValidationError
from truemark.store import Store


class DueCheck(NamedTuple):
    plan_id: int
    code: str
    target: str
    last_pass_on: date | None
    due_on: date
    days_overdue: int
    state: str


class TrendRow(NamedTuple):
    plan_id: int
    code: str
    target: str
    unit: str
    results: int
    passes: int
    fails: int
    compliance_pct: Decimal
    first_deviation: Decimal | None
    last_deviation: Decimal | None
    drift: Decimal | None
    mean_deviation: Decimal | None
    max_abs_deviation: Decimal | None
    consecutive_fails: int
    quarantined: bool


def _state(quarantined: bool, due_on: date, as_of: date) -> str:
    if quarantined:
        return "quarantined"
    if due_on < as_of:
        return "overdue"
    return "due" if due_on == as_of else "due_soon"


def due_checks(store: Store, *, as_of: date, within_days: int = 0) -> list[DueCheck]:
    """Active plans due by ``as_of + within_days``, worst first.

    Quarantined targets are always listed: their recheck is due
    immediately whatever the interval arithmetic says. Retired
    plans never appear, even when their target is quarantined by
    another plan — that plan carries the row instead.
    """
    if within_days < 0:
        raise ValidationError(f"within_days must not be negative, got {within_days}")
    horizon = as_of + timedelta(days=within_days)
    rows: list[DueCheck] = []
    for plan in list_plans(store, active_only=True):
        passed_on = last_pass_on(store, plan.id)
        due_on = next_due(plan, passed_on)
        quarantined = is_quarantined(store, standard_id=plan.standard_id, asset_id=plan.asset_id)
        if due_on > horizon and not quarantined:
            continue
        rows.append(
            DueCheck(
                plan_id=plan.id,
                code=plan.code,
                target=target_label(store, plan),
                last_pass_on=passed_on,
                due_on=due_on,
                days_overdue=(as_of - due_on).days,
                state=_state(quarantined, due_on, as_of),
            )
        )
    return sorted(rows, key=lambda row: (row.due_on, row.code))


def _pct(passes: int, total: int) -> Decimal:
    if total == 0:
        return Decimal("100.0")
    return (Decimal(passes) * 100 / Decimal(total)).quantize(Decimal("0.1"))


def trend_report(store: Store, *, plan_id: int | None = None) -> list[TrendRow]:
    """One drift row per plan (or a single plan), ordered by code."""
    plans = list_plans(store)
    if plan_id is not None:
        plans = [plan for plan in plans if plan.id == plan_id]
        if not plans:
            raise ValidationError(f"check plan not found: {plan_id}")
    rows: list[TrendRow] = []
    for plan in plans:
        results = list_results(store, plan.id)
        deviations = [result.deviation for result in results]
        passes = sum(1 for result in results if result.outcome == "pass")
        trailing = 0
        for result in reversed(results):
            if result.outcome != "fail":
                break
            trailing += 1
        rows.append(
            TrendRow(
                plan_id=plan.id,
                code=plan.code,
                target=target_label(store, plan),
                unit=plan.unit,
                results=len(results),
                passes=passes,
                fails=len(results) - passes,
                compliance_pct=_pct(passes, len(results)),
                first_deviation=deviations[0] if deviations else None,
                last_deviation=deviations[-1] if deviations else None,
                drift=(deviations[-1] - deviations[0]) if len(deviations) > 1 else None,
                mean_deviation=(
                    (sum(deviations, Decimal(0)) / len(deviations)).quantize(Decimal("0.0001"))
                    if deviations
                    else None
                ),
                max_abs_deviation=max((abs(d) for d in deviations), default=None),
                consecutive_fails=trailing,
                quarantined=is_quarantined(
                    store, standard_id=plan.standard_id, asset_id=plan.asset_id
                ),
            )
        )
    return rows


class ComplianceSummary(NamedTuple):
    as_of: date
    active_plans: int
    retired_plans: int
    results: int
    passes: int
    fails: int
    compliance_pct: Decimal
    open_quarantines: int
    overdue_plans: int
    due_soon_plans: int


def compliance_summary(store: Store, *, as_of: date, within_days: int = 7) -> ComplianceSummary:
    """Headline check compliance as of a day.

    Compliance is passes over all recorded results; a plan with no
    results yet does not drag the rate down, but it does show up
    in the overdue count once its first interval has elapsed.
    """
    plans = list_plans(store)
    trend = trend_report(store)
    due = due_checks(store, as_of=as_of, within_days=within_days)
    total = sum(row.results for row in trend)
    passes = sum(row.passes for row in trend)
    row = store.query_one(
        "SELECT COUNT(*) AS open_count FROM check_quarantines WHERE status = 'open'", ()
    )
    return ComplianceSummary(
        as_of=as_of,
        active_plans=sum(1 for plan in plans if plan.active),
        retired_plans=sum(1 for plan in plans if not plan.active),
        results=total,
        passes=passes,
        fails=total - passes,
        compliance_pct=_pct(passes, total),
        open_quarantines=int(row["open_count"]) if row is not None else 0,
        overdue_plans=sum(1 for item in due if item.state in ("overdue", "quarantined")),
        due_soon_plans=sum(1 for item in due if item.state in ("due", "due_soon")),
    )
