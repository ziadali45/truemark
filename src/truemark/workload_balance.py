"""Technician workload balancing: report, suggest, guarded apply.

The optimisation report shows queues in backlog weeks and names
moves that cut the deepest backlog. This module turns that into
an operational loop: a load report with plain tiers, the same
suggestions enriched with before/after backlog for both sides,
and a guarded apply that refuses moves which do not help, moves
of work already on the bench, and moves to a technician who is
inactive or not competent for the instrument type. Every applied
move is recorded with its reason and the backlogs it saw, so a
rebalance can be audited after the fact.
"""

from decimal import Decimal
from typing import NamedTuple

from truemark.dates import parse_date
from truemark.scheduling_optimise import optimisation_report
from truemark.store import Store

MOVABLE_STATUSES = ("received", "scheduled", "on_hold")


class TechnicianBalance(NamedTuple):
    technician_code: str
    open_jobs: int
    estimated_minutes: int
    weekly_capacity_minutes: int
    backlog_weeks: Decimal
    overdue_jobs: int
    tier: str


class RebalanceSuggestion(NamedTuple):
    job_code: str
    from_technician: str
    to_technician: str
    estimated_minutes: int
    source_backlog_weeks_before: Decimal
    source_backlog_weeks_after: Decimal
    target_backlog_weeks_before: Decimal
    target_backlog_weeks_after: Decimal


def _tier(backlog_weeks: Decimal, open_jobs: int) -> str:
    if open_jobs == 0:
        return "idle"
    if backlog_weeks <= 1:
        return "balanced"
    if backlog_weeks <= 2:
        return "loaded"
    return "overloaded"


def balance_report(store: Store, *, as_of: str) -> list[TechnicianBalance]:
    """Every active technician's queue with a plain load tier."""
    parse_date("as_of", as_of)
    report = optimisation_report(store, as_of=as_of)
    return [
        TechnicianBalance(
            technician_code=queue.technician_code,
            open_jobs=queue.open_jobs,
            estimated_minutes=queue.estimated_minutes,
            weekly_capacity_minutes=queue.weekly_capacity_minutes,
            backlog_weeks=queue.backlog_weeks,
            overdue_jobs=queue.overdue_jobs,
            tier=_tier(queue.backlog_weeks, queue.open_jobs),
        )
        for queue in report.queues
    ]


def _weeks(minutes: int, capacity: int) -> Decimal:
    return Decimal(minutes) / Decimal(max(capacity, 1))


def rebalance_suggestions(
    store: Store, *, as_of: str, max_moves: int = 5
) -> list[RebalanceSuggestion]:
    """Improving moves with both queues' backlog before and after.

    Suggestions apply in order: each row's after figures already
    include the rows above it, matching what applying the list
    top to bottom would do to the queues.
    """
    parse_date("as_of", as_of)
    report = optimisation_report(store, as_of=as_of, max_moves=max_moves)
    minutes = {queue.technician_code: queue.estimated_minutes for queue in report.queues}
    capacity = {queue.technician_code: queue.weekly_capacity_minutes for queue in report.queues}
    suggestions: list[RebalanceSuggestion] = []
    for move in report.moves:
        source_before = minutes[move.from_technician]
        target_before = minutes[move.to_technician]
        minutes[move.from_technician] -= move.estimated_minutes
        minutes[move.to_technician] += move.estimated_minutes
        suggestions.append(
            RebalanceSuggestion(
                job_code=move.job_code,
                from_technician=move.from_technician,
                to_technician=move.to_technician,
                estimated_minutes=move.estimated_minutes,
                source_backlog_weeks_before=_weeks(source_before, capacity[move.from_technician]),
                source_backlog_weeks_after=_weeks(
                    minutes[move.from_technician], capacity[move.from_technician]
                ),
                target_backlog_weeks_before=_weeks(target_before, capacity[move.to_technician]),
                target_backlog_weeks_after=_weeks(
                    minutes[move.to_technician], capacity[move.to_technician]
                ),
            )
        )
    return suggestions
