"""Reporting over budget improvement tracking.

The summary answers the review questions: how much improvement
work is open, what is overdue, and whether completed work
actually moved expanded uncertainty. Overdue means open past its
due date — completed work is never overdue, however late it
closed, because the point is the work still owed. The progress
view compares the latest recorded estimate with the baseline and
target snapshots, expressing movement as the share of the
promised reduction already achieved.
"""

from datetime import date
from decimal import Decimal
from typing import NamedTuple

from truemark import records
from truemark.budget_improvements import BudgetImprovement, get_improvement, list_updates
from truemark.dates import parse_date
from truemark.errors import ValidationError
from truemark.store import Store


class ImprovementProgress(NamedTuple):
    improvement_id: int
    code: str
    component_name: str
    status: str
    baseline_estimate: Decimal
    latest_estimate: Decimal
    target_estimate: Decimal
    achieved_pct: Decimal
    baseline_expanded: Decimal
    latest_expanded: Decimal
    updates: int


def improvement_progress(store: Store, improvement_id: int) -> ImprovementProgress:
    """Latest recorded position against baseline and target."""
    improvement = get_improvement(store, improvement_id)
    updates = list_updates(store, improvement_id)
    latest_estimate = updates[-1].component_estimate if updates else improvement.baseline_estimate
    latest_expanded = updates[-1].expanded if updates else improvement.baseline_expanded
    promised = improvement.baseline_estimate - improvement.target_estimate
    achieved = (improvement.baseline_estimate - latest_estimate) / promised * 100
    return ImprovementProgress(
        improvement_id=improvement.id,
        code=improvement.code,
        component_name=improvement.component_name,
        status=improvement.status,
        baseline_estimate=improvement.baseline_estimate,
        latest_estimate=latest_estimate,
        target_estimate=improvement.target_estimate,
        achieved_pct=achieved,
        baseline_expanded=improvement.baseline_expanded,
        latest_expanded=latest_expanded,
        updates=len(updates),
    )


class OverdueImprovement(NamedTuple):
    id: int
    code: str
    procedure_id: int
    component_name: str
    owner: str
    due_on: date
    days_overdue: int


def overdue_improvements(store: Store, *, as_of: str) -> list[OverdueImprovement]:
    """Open improvements past due, most overdue first."""
    day = parse_date("as_of", as_of)
    rows = store.query_all(
        "SELECT id, code, procedure_id, component_name, owner, due_on"
        " FROM budget_improvements"
        " WHERE status IN ('open', 'in_progress') AND due_on < ?"
        " ORDER BY due_on, code",
        (day.isoformat(),),
    )
    return [
        OverdueImprovement(
            id=int(row["id"]),
            code=str(row["code"]),
            procedure_id=int(row["procedure_id"]),
            component_name=str(row["component_name"]),
            owner=str(row["owner"]),
            due_on=date.fromisoformat(str(row["due_on"])),
            days_overdue=(day - date.fromisoformat(str(row["due_on"]))).days,
        )
        for row in rows
    ]


class ImprovementSummary(NamedTuple):
    open_count: int
    in_progress_count: int
    completed_count: int
    abandoned_count: int
    overdue_count: int
    owners: int


def improvement_summary(store: Store, *, as_of: str) -> ImprovementSummary:
    """Status totals plus the overdue count at the as-of date."""
    day = parse_date("as_of", as_of)
    row = store.query_one(
        "SELECT"
        " SUM(CASE WHEN status = 'open' THEN 1 ELSE 0 END) AS open_count,"
        " SUM(CASE WHEN status = 'in_progress' THEN 1 ELSE 0 END) AS progress_count,"
        " SUM(CASE WHEN status = 'completed' THEN 1 ELSE 0 END) AS completed_count,"
        " SUM(CASE WHEN status = 'abandoned' THEN 1 ELSE 0 END) AS abandoned_count,"
        " SUM(CASE WHEN status IN ('open', 'in_progress') AND due_on < ?"
        "     THEN 1 ELSE 0 END) AS overdue_count,"
        " COUNT(DISTINCT owner) AS owners"
        " FROM budget_improvements",
        (day.isoformat(),),
    )
    if row is None:
        raise ValidationError("improvement summary query returned no row")
    return ImprovementSummary(
        open_count=int(row["open_count"] or 0),
        in_progress_count=int(row["progress_count"] or 0),
        completed_count=int(row["completed_count"] or 0),
        abandoned_count=int(row["abandoned_count"] or 0),
        overdue_count=int(row["overdue_count"] or 0),
        owners=int(row["owners"] or 0),
    )


def dominant_open(store: Store, *, limit: int = 10) -> list[BudgetImprovement]:
    """Open improvements ranked by baseline variance share, largest first.

    The review agenda order: the component owning most of its
    budget's variance is where delay costs the most.
    """
    if isinstance(limit, bool) or limit < 1:
        raise ValidationError(f"limit must be a positive integer, got {limit!r}")
    rows = records.list_records(
        store,
        BudgetImprovement,
        "SELECT id, code, procedure_id, component_name, owner, status,"
        " baseline_estimate, baseline_share_pct, baseline_expanded, leverage_pct,"
        " target_estimate, opened_on, due_on, closed_on, outcome_note, opened_by"
        " FROM budget_improvements WHERE status IN ('open', 'in_progress')",
    )
    ranked = sorted(rows, key=lambda item: (-item.baseline_share_pct, item.code))
    return ranked[:limit]


class OwnerWorkload(NamedTuple):
    owner: str
    open_count: int
    overdue_count: int
    completed_count: int
    largest_share_pct: Decimal


def owner_workload(store: Store, *, as_of: str) -> list[OwnerWorkload]:
    """Open and overdue improvement work grouped by owner.

    The review question is concentration: one owner carrying
    every dominant component is a scheduling risk, however good
    the individual plans look. Owners with only closed work are
    omitted; their record lives in the summary counts.
    """
    day = parse_date("as_of", as_of)
    rows = store.query_all(
        "SELECT owner,"
        " SUM(CASE WHEN status IN ('open', 'in_progress') THEN 1 ELSE 0 END) AS open_count,"
        " SUM(CASE WHEN status IN ('open', 'in_progress') AND due_on < ?"
        "     THEN 1 ELSE 0 END) AS overdue_count,"
        " SUM(CASE WHEN status = 'completed' THEN 1 ELSE 0 END) AS completed_count,"
        " MAX(CASE WHEN status IN ('open', 'in_progress')"
        "     THEN CAST(baseline_share_pct AS REAL) END) AS largest_share"
        " FROM budget_improvements GROUP BY owner"
        " HAVING open_count > 0 ORDER BY overdue_count DESC, open_count DESC, owner",
        (day.isoformat(),),
    )
    return [
        OwnerWorkload(
            owner=str(row["owner"]),
            open_count=int(row["open_count"] or 0),
            overdue_count=int(row["overdue_count"] or 0),
            completed_count=int(row["completed_count"] or 0),
            largest_share_pct=Decimal(str(row["largest_share"] or 0)),
        )
        for row in rows
    ]


class StaleImprovement(NamedTuple):
    id: int
    code: str
    component_name: str
    owner: str
    opened_on: date
    last_update_on: date | None
    days_since_update: int


def stale_improvements(store: Store, *, as_of: str, stale_days: int = 30) -> list[StaleImprovement]:
    """Open work with no progress update inside the stale window.

    Silence is the failure mode improvement tracking exists to
    catch: work can be in date and still abandoned in practice.
    The clock runs from the latest update, or from opening when
    nobody has recorded progress yet.
    """
    if isinstance(stale_days, bool) or stale_days < 1:
        raise ValidationError(f"stale_days must be a positive integer, got {stale_days!r}")
    day = parse_date("as_of", as_of)
    rows = store.query_all(
        "SELECT i.id, i.code, i.component_name, i.owner, i.opened_on,"
        " MAX(u.recorded_on) AS last_update_on"
        " FROM budget_improvements i"
        " LEFT JOIN budget_improvement_updates u ON u.improvement_id = i.id"
        " WHERE i.status IN ('open', 'in_progress')"
        " GROUP BY i.id, i.code, i.component_name, i.owner, i.opened_on"
        " ORDER BY i.code",
    )
    stale = []
    for row in rows:
        opened = date.fromisoformat(str(row["opened_on"]))
        last = row["last_update_on"]
        last_day = date.fromisoformat(str(last)) if last else None
        silent_since = last_day or opened
        days = (day - silent_since).days
        if days >= stale_days:
            stale.append(
                StaleImprovement(
                    id=int(row["id"]),
                    code=str(row["code"]),
                    component_name=str(row["component_name"]),
                    owner=str(row["owner"]),
                    opened_on=opened,
                    last_update_on=last_day,
                    days_since_update=days,
                )
            )
    return sorted(stale, key=lambda item: (-item.days_since_update, item.code))
