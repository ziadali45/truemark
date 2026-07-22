"""Job scheduling optimisation report.

Ten small jobs and two large ones are not the same load, and a
technician booked weeks deep beside an idle colleague is a
scheduling failure, not a capacity one. This report estimates
open-job minutes from the procedure template, expresses each queue
as weeks of that technician's capacity, and suggests moves that
actually reduce the deepest backlog. Nothing moves a job; it
reports, and a human decides.
"""

from datetime import date
from decimal import Decimal
from typing import NamedTuple

from truemark import records
from truemark.competencies import may_take
from truemark.dates import parse_date
from truemark.errors import ValidationError
from truemark.scheduling import OPEN_STATUSES
from truemark.specs import Technician
from truemark.store import Store
from truemark.technicians import list_technicians

DEFAULT_JOB_MINUTES = 60
_OPEN = ", ".join("?" for _ in OPEN_STATUSES)


class TechnicianQueue(NamedTuple):
    technician_code: str
    open_jobs: int
    estimated_minutes: int
    weekly_capacity_minutes: int
    backlog_weeks: Decimal
    overdue_jobs: int


class MoveSuggestion(NamedTuple):
    job_code: str
    from_technician: str
    to_technician: str
    estimated_minutes: int
    promised_on: date | None
    backlog_weeks_saved: Decimal


class UnassignedJob(NamedTuple):
    job_code: str
    instrument_type: str
    promised_on: date | None
    days_to_promise: int | None
    suggested_technician: str


class OptimisationReport(NamedTuple):
    queues: tuple[TechnicianQueue, ...]
    moves: tuple[MoveSuggestion, ...]
    unassigned: tuple[UnassignedJob, ...]
    imbalance_weeks: Decimal


class _JobRow(NamedTuple):
    code: str
    technician_id: int | None
    promised_on: date | None
    instrument_type: str
    minutes: int


def _open_jobs(store: Store) -> list[_JobRow]:
    return records.list_records(
        store,
        _JobRow,
        "SELECT j.code, j.technician_id, j.promised_on, i.instrument_type,"
        " COALESCE(p.estimated_minutes, ?) AS minutes"
        " FROM calibration_jobs j JOIN instruments i ON i.id = j.instrument_id"
        " LEFT JOIN procedures p ON p.id = j.procedure_id"
        f" WHERE j.status IN ({_OPEN}) ORDER BY j.promised_on, j.code",
        (DEFAULT_JOB_MINUTES, *OPEN_STATUSES),
    )


def optimisation_report(store: Store, *, as_of: str, max_moves: int = 5) -> OptimisationReport:
    """Queues in backlog weeks, improving moves, unassigned urgency."""
    on = parse_date("as_of", as_of)
    if isinstance(max_moves, bool) or not isinstance(max_moves, int) or max_moves < 0:
        raise ValidationError(f"max_moves must be a non-negative integer, got {max_moves!r}")
    technicians = [tech for tech in list_technicians(store) if tech.active]
    jobs = _open_jobs(store)
    minutes = {tech.id: 0 for tech in technicians}
    counts = {tech.id: 0 for tech in technicians}
    overdue = {tech.id: 0 for tech in technicians}
    for job in jobs:
        if job.technician_id is None or job.technician_id not in minutes:
            continue
        minutes[job.technician_id] += job.minutes
        counts[job.technician_id] += 1
        if job.promised_on is not None and job.promised_on < on:
            overdue[job.technician_id] += 1
    queues = tuple(
        sorted(
            (
                TechnicianQueue(
                    tech.code,
                    counts[tech.id],
                    minutes[tech.id],
                    tech.weekly_capacity_minutes,
                    Decimal(minutes[tech.id]) / Decimal(max(tech.weekly_capacity_minutes, 1)),
                    overdue[tech.id],
                )
                for tech in technicians
            ),
            key=lambda queue: (-queue.backlog_weeks, queue.technician_code),
        )
    )
    imbalance = queues[0].backlog_weeks - queues[-1].backlog_weeks if queues else Decimal(0)
    moves = _suggest_moves(store, technicians, jobs, minutes, on, max_moves)
    unassigned = _unassigned(store, technicians, jobs, minutes, on)
    return OptimisationReport(queues, moves, unassigned, imbalance)


def _suggest_moves(
    store: Store,
    technicians: list[Technician],
    jobs: list[_JobRow],
    minutes: dict[int, int],
    on: date,
    max_moves: int,
) -> tuple[MoveSuggestion, ...]:
    """Latest-promised jobs from the deepest queue, while moves help."""
    if len(technicians) < 2 or max_moves == 0:
        return ()
    by_id = {tech.id: tech for tech in technicians}
    load = dict(minutes)
    suggestions: list[MoveSuggestion] = []
    movable = sorted(
        (job for job in jobs if job.technician_id in load),
        key=lambda job: (job.promised_on or date.max, job.code),
        reverse=True,
    )
    for job in movable:
        if len(suggestions) >= max_moves or job.technician_id is None:
            break
        deepest = max(load.values())
        if load[job.technician_id] < deepest:
            continue
        targets = [
            tech
            for tech in technicians
            if tech.id != job.technician_id
            and load[tech.id] + job.minutes < deepest
            and may_take(store, tech.id, job.instrument_type, on=on)
        ]
        if not targets:
            continue
        target = min(targets, key=lambda tech: (load[tech.id], tech.code))
        source = by_id[job.technician_id]
        load[job.technician_id] -= job.minutes
        load[target.id] += job.minutes
        suggestions.append(
            MoveSuggestion(
                job.code,
                source.code,
                target.code,
                job.minutes,
                job.promised_on,
                Decimal(job.minutes) / Decimal(max(source.weekly_capacity_minutes, 1)),
            )
        )
    return tuple(suggestions)


def _unassigned(
    store: Store,
    technicians: list[Technician],
    jobs: list[_JobRow],
    minutes: dict[int, int],
    on: date,
) -> tuple[UnassignedJob, ...]:
    """Unassigned open jobs, most urgent promise first, with a suggestion."""
    rows: list[UnassignedJob] = []
    for job in jobs:
        if job.technician_id is not None:
            continue
        eligible = [
            tech for tech in technicians if may_take(store, tech.id, job.instrument_type, on=on)
        ]
        suggested = min(eligible, key=lambda tech: (minutes[tech.id], tech.code), default=None)
        rows.append(
            UnassignedJob(
                job.code,
                job.instrument_type,
                job.promised_on,
                (job.promised_on - on).days if job.promised_on else None,
                suggested.code if suggested else "",
            )
        )
    rows.sort(key=lambda row: (row.promised_on is None, row.promised_on or date.max, row.job_code))
    return tuple(rows)


def optimisation_queues(store: Store, *, as_of: str) -> list[TechnicianQueue]:
    """Technician queues in backlog weeks, for the schedule table."""
    return list(optimisation_report(store, as_of=as_of).queues)


def optimisation_moves(store: Store, *, as_of: str) -> list[MoveSuggestion]:
    """Moves that cut the deepest backlog, for the schedule table."""
    return list(optimisation_report(store, as_of=as_of).moves)


def optimisation_unassigned(store: Store, *, as_of: str) -> list[UnassignedJob]:
    """Unassigned jobs by urgency, for the schedule table."""
    return list(optimisation_report(store, as_of=as_of).unassigned)
