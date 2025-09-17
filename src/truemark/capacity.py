"""Capacity planning: estimated minutes against technician weeks.

Each procedure carries an estimated duration; each technician a
weekly capacity. A job's estimate comes from its procedure, or from
its point count when no procedure is linked (15 minutes per point,
minimum 30). Load is the estimated minutes of open jobs promised in
the week; unpromised open jobs count toward the current week.
Assignment suggestions respect competency records and remaining
capacity, preferring the technician with the most headroom.
"""

from datetime import date, timedelta
from typing import NamedTuple

from truemark.competencies import current_competency, has_any_records
from truemark.dates import parse_date
from truemark.errors import ConflictError, ValidationError
from truemark.instruments import get_instrument
from truemark.jobs import get_job
from truemark.procedures import get_procedure
from truemark.records import audit_change
from truemark.specs import Procedure, Technician
from truemark.store import Store
from truemark.technicians import get_technician, list_technicians

OPEN_STATUSES = ("received", "scheduled", "in_progress", "on_hold", "awaiting_review")


def set_estimated_minutes(
    store: Store, *, actor: str, procedure_id: int, estimated_minutes: int
) -> Procedure:
    procedure = get_procedure(store, procedure_id)
    if not 1 <= estimated_minutes <= 10080:
        raise ValidationError("estimated minutes must be between 1 and 10080")
    if procedure.estimated_minutes == estimated_minutes:
        raise ConflictError(f"procedure {procedure.code} estimate is unchanged")
    with store.mutation(actor) as actor:
        store.execute(
            "UPDATE procedures SET estimated_minutes = ? WHERE id = ?",
            (estimated_minutes, procedure_id),
        )
        detail = f"{procedure.estimated_minutes} -> {estimated_minutes} minutes"
        audit_change(store, actor, "procedure.estimate", "procedure", procedure_id, detail)
    return get_procedure(store, procedure_id)


def set_weekly_capacity(
    store: Store, *, actor: str, technician_id: int, weekly_capacity_minutes: int
) -> Technician:
    technician = get_technician(store, technician_id)
    if not 0 <= weekly_capacity_minutes <= 10080:
        raise ValidationError("weekly capacity must be between 0 and 10080 minutes")
    if technician.weekly_capacity_minutes == weekly_capacity_minutes:
        raise ConflictError(f"technician {technician.code} capacity is unchanged")
    with store.mutation(actor) as actor:
        store.execute(
            "UPDATE technicians SET weekly_capacity_minutes = ? WHERE id = ?",
            (weekly_capacity_minutes, technician_id),
        )
        detail = f"{technician.weekly_capacity_minutes} -> {weekly_capacity_minutes} minutes"
        audit_change(store, actor, "technician.capacity", "technician", technician_id, detail)
    return get_technician(store, technician_id)


def job_estimate_minutes(store: Store, job_id: int) -> int:
    job = get_job(store, job_id)
    if job.procedure_id is not None:
        return get_procedure(store, job.procedure_id).estimated_minutes
    row = store.query_one(
        "SELECT COUNT(*) AS points FROM measurement_points WHERE job_id = ?", (job_id,)
    )
    points = int(row["points"]) if row is not None else 0
    return max(30, 15 * points)


def week_bounds(on: date) -> tuple[date, date]:
    monday = on - timedelta(days=on.weekday())
    return monday, monday + timedelta(days=6)


class TechnicianLoad(NamedTuple):
    technician_code: str
    capacity_minutes: int
    booked_minutes: int
    headroom_minutes: int
    open_jobs: int
    utilisation_pct: float | None


def technician_load(store: Store, technician_id: int, *, week_of: str) -> TechnicianLoad:
    technician = get_technician(store, technician_id)
    monday, sunday = week_bounds(parse_date("week_of", week_of))
    placeholders = ", ".join("?" for _ in OPEN_STATUSES)
    rows = store.query_all(
        "SELECT j.id, p.estimated_minutes AS procedure_minutes,"
        " (SELECT COUNT(*) FROM measurement_points mp WHERE mp.job_id = j.id) AS points"
        " FROM calibration_jobs j LEFT JOIN procedures p ON p.id = j.procedure_id"
        f" WHERE j.technician_id = ? AND j.status IN ({placeholders})"
        " AND (j.promised_on IS NULL OR j.promised_on BETWEEN ? AND ?)",
        (technician_id, *OPEN_STATUSES, monday.isoformat(), sunday.isoformat()),
    )
    booked = sum(
        int(row["procedure_minutes"])
        if row["procedure_minutes"] is not None
        else max(30, 15 * int(row["points"]))
        for row in rows
    )
    capacity = technician.weekly_capacity_minutes
    return TechnicianLoad(
        technician_code=technician.code,
        capacity_minutes=capacity,
        booked_minutes=booked,
        headroom_minutes=capacity - booked,
        open_jobs=len(rows),
        utilisation_pct=round(100.0 * booked / capacity, 1) if capacity else None,
    )


def capacity_report(store: Store, *, week_of: str) -> list[TechnicianLoad]:
    """Load for every active technician from one grouped query.

    The per-job estimate rule (procedure minutes, else 15 per
    point with a 30 floor) is expressed once in SQL so the report
    does not issue a load query per technician.
    """
    monday, sunday = week_bounds(parse_date("week_of", week_of))
    placeholders = ", ".join("?" for _ in OPEN_STATUSES)
    rows = store.query_all(
        "SELECT t.code, t.weekly_capacity_minutes AS capacity,"
        " COUNT(j.id) AS open_jobs,"
        " COALESCE(SUM(CASE WHEN p.estimated_minutes IS NOT NULL"
        "   THEN p.estimated_minutes"
        "   ELSE MAX(30, 15 * (SELECT COUNT(*) FROM measurement_points mp"
        "                      WHERE mp.job_id = j.id)) END), 0) AS booked"
        " FROM technicians t"
        " LEFT JOIN calibration_jobs j ON j.technician_id = t.id"
        f"   AND j.status IN ({placeholders})"
        "   AND (j.promised_on IS NULL OR j.promised_on BETWEEN ? AND ?)"
        " LEFT JOIN procedures p ON p.id = j.procedure_id"
        " WHERE t.active = 1 GROUP BY t.id, t.code, t.weekly_capacity_minutes",
        (*OPEN_STATUSES, monday.isoformat(), sunday.isoformat()),
    )
    loads = [
        TechnicianLoad(
            technician_code=str(row["code"]),
            capacity_minutes=int(row["capacity"]),
            booked_minutes=int(row["booked"]),
            headroom_minutes=int(row["capacity"]) - int(row["booked"]),
            open_jobs=int(row["open_jobs"]),
            utilisation_pct=(
                round(100.0 * int(row["booked"]) / int(row["capacity"]), 1)
                if int(row["capacity"])
                else None
            ),
        )
        for row in rows
    ]
    return sorted(loads, key=lambda load: load.headroom_minutes)


class AssignmentSuggestion(NamedTuple):
    technician_code: str
    headroom_minutes: int
    fits: bool
    competent: bool


def suggest_assignment(store: Store, job_id: int, *, week_of: str) -> list[AssignmentSuggestion]:
    """Rank active technicians for a job by competency then headroom."""
    job = get_job(store, job_id)
    instrument = get_instrument(store, job.instrument_id)
    estimate = job_estimate_minutes(store, job_id)
    suggestions: list[AssignmentSuggestion] = []
    for technician in list_technicians(store, active_only=True):
        competent = not has_any_records(store, technician.id) or (
            current_competency(store, technician.id, instrument.instrument_type, on=job.received_on)
            is not None
        )
        load = technician_load(store, technician.id, week_of=week_of)
        suggestions.append(
            AssignmentSuggestion(
                technician_code=technician.code,
                headroom_minutes=load.headroom_minutes,
                fits=load.headroom_minutes >= estimate,
                competent=competent,
            )
        )
    return sorted(
        suggestions,
        key=lambda entry: (not entry.competent, not entry.fits, -entry.headroom_minutes),
    )
