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

from truemark import records
from truemark.capacity import job_estimate_minutes
from truemark.competencies import require_competent
from truemark.dates import parse_date
from truemark.errors import BlockedError, ConflictError
from truemark.instruments import get_instrument
from truemark.jobs import get_job, require_competency
from truemark.scheduling_optimise import optimisation_report
from truemark.store import Store
from truemark.technicians import get_technician
from truemark.validation import require_text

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


class RebalanceMove(NamedTuple):
    id: int
    job_id: int
    from_technician_id: int | None
    to_technician_id: int
    moved_by: str
    moved_on: str
    reason: str
    estimated_minutes: int
    source_backlog_minutes: int
    target_backlog_minutes: int
    override_guard: bool


_MOVE_COLUMNS = (
    "id, job_id, from_technician_id, to_technician_id, moved_by, moved_on,"
    " reason, estimated_minutes, source_backlog_minutes,"
    " target_backlog_minutes, override_guard"
)


def _backlog_minutes(store: Store, as_of: str) -> dict[str, int]:
    report = optimisation_report(store, as_of=as_of)
    return {queue.technician_code: queue.estimated_minutes for queue in report.queues}


def apply_rebalance(
    store: Store,
    *,
    actor: str,
    job_id: int,
    to_technician_id: int,
    moved_on: str,
    reason: str,
    override_guard: bool = False,
) -> RebalanceMove:
    """Move one job to another technician, guarded and audited.

    Refused: work already in progress or awaiting review, an
    inactive or same technician, a technician not competent for
    the instrument type or below the procedure requirement, and —
    unless ``override_guard`` is set with its reason — a move
    that leaves the target queue deeper than the source queue was,
    which is churn rather than balancing.
    """
    day = parse_date("moved_on", moved_on)
    cleaned_reason = require_text("reason", reason)
    with store.mutation(actor) as actor:
        job = get_job(store, job_id)
        if job.status.value not in MOVABLE_STATUSES:
            raise ConflictError(
                f"job {job.code} is {job.status.value}; only "
                f"{', '.join(MOVABLE_STATUSES)} jobs can be rebalanced"
            )
        target = get_technician(store, to_technician_id)
        if not target.active:
            raise ConflictError(f"technician {target.code} is inactive")
        if job.technician_id == to_technician_id:
            raise ConflictError(f"job {job.code} already sits with {target.code}")
        require_competency(store, job, to_technician_id)
        instrument = get_instrument(store, job.instrument_id)
        require_competent(store, to_technician_id, instrument.instrument_type, on=day)
        estimate = job_estimate_minutes(store, job_id)
        backlogs = _backlog_minutes(store, moved_on)
        source = get_technician(store, job.technician_id) if job.technician_id is not None else None
        source_backlog = backlogs.get(source.code, 0) if source else 0
        target_backlog = backlogs.get(target.code, 0)
        if not override_guard and target_backlog + estimate > source_backlog:
            raise BlockedError(
                f"moving {job.code} ({estimate} min) would leave {target.code} at "
                f"{target_backlog + estimate} backlog minutes, deeper than the "
                f"source queue's {source_backlog}; pass override with a reason "
                "if this is deliberate"
            )
        records.update_fields(
            store, "calibration_jobs", job_id, {"technician_id": to_technician_id}
        )
        move_id = records.insert_fields(
            store,
            "rebalance_moves",
            {
                "job_id": job_id,
                "from_technician_id": job.technician_id,
                "to_technician_id": to_technician_id,
                "moved_by": actor,
                "moved_on": day.isoformat(),
                "reason": cleaned_reason,
                "estimated_minutes": estimate,
                "source_backlog_minutes": source_backlog,
                "target_backlog_minutes": target_backlog,
                "override_guard": 1 if override_guard else 0,
            },
        )
        records.audit_change(
            store,
            actor,
            "job.rebalance",
            "job",
            job_id,
            f"{source.code if source else 'unassigned'} -> {target.code}: {cleaned_reason}",
        )
    return get_rebalance_move(store, move_id)


def get_rebalance_move(store: Store, move_id: int) -> RebalanceMove:
    return records.get_record(
        store, RebalanceMove, "rebalance_moves", _MOVE_COLUMNS, move_id, "rebalance move"
    )


class RebalanceOutcome(NamedTuple):
    job_code: str
    to_technician: str
    applied: bool
    detail: str


class RebalanceBatch(NamedTuple):
    applied: int
    skipped: int
    outcomes: tuple[RebalanceOutcome, ...]


def apply_suggestions(
    store: Store, *, actor: str, as_of: str, reason: str, max_moves: int = 5
) -> RebalanceBatch:
    """Apply the current suggestions in order, skipping refusals.

    Each move is guarded on its own: a suggestion that no longer
    helps by the time its turn comes is skipped with the refusal
    recorded in the outcome, and the rest still apply.
    """
    parse_date("as_of", as_of)
    require_text("reason", reason)
    suggestions = rebalance_suggestions(store, as_of=as_of, max_moves=max_moves)
    outcomes: list[RebalanceOutcome] = []
    for suggestion in suggestions:
        job = records.get_by_code(
            store, _JobRef, "calibration_jobs", "id, code", suggestion.job_code, "job"
        )
        target = records.get_by_code(
            store, _JobRef, "technicians", "id, code", suggestion.to_technician, "technician"
        )
        try:
            apply_rebalance(
                store,
                actor=actor,
                job_id=job.id,
                to_technician_id=target.id,
                moved_on=as_of,
                reason=reason,
            )
        except (BlockedError, ConflictError) as refusal:
            outcomes.append(
                RebalanceOutcome(suggestion.job_code, suggestion.to_technician, False, str(refusal))
            )
        else:
            outcomes.append(
                RebalanceOutcome(suggestion.job_code, suggestion.to_technician, True, "applied")
            )
    applied = sum(1 for outcome in outcomes if outcome.applied)
    return RebalanceBatch(
        applied=applied, skipped=len(outcomes) - applied, outcomes=tuple(outcomes)
    )


class _JobRef(NamedTuple):
    id: int
    code: str


def list_rebalance_moves(
    store: Store,
    *,
    to_technician_id: int | None = None,
    limit: int | None = None,
    offset: int = 0,
) -> list[RebalanceMove]:
    return records.list_filtered(
        store,
        RebalanceMove,
        "rebalance_moves",
        _MOVE_COLUMNS,
        [("to_technician_id", to_technician_id)],
        "moved_on, id",
        (limit, offset),
    )
