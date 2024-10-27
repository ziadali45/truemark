"""Due-date scheduling queries over instruments and open jobs."""

from datetime import date, timedelta
from typing import NamedTuple

from truemark.errors import ValidationError
from truemark.records import row_day, row_int, row_optional_day, row_text
from truemark.specs import JobStatus
from truemark.store import Store

OPEN_STATUSES = ("received", "scheduled", "in_progress", "on_hold", "awaiting_review")


class DueInstrument(NamedTuple):
    instrument_id: int
    customer_id: int
    code: str
    description: str
    next_due_on: date
    days_until_due: int
    overdue: bool


def due_instruments(store: Store, *, as_of: date, within_days: int = 30) -> list[DueInstrument]:
    """Active instruments due on or before ``as_of + within_days``.

    Overdue instruments (due before ``as_of``) are included and flagged;
    instruments never calibrated have no due date and are reported by
    :func:`never_calibrated` instead of silently appearing here.
    """
    if within_days < 0:
        raise ValidationError(f"within_days must not be negative, got {within_days}")
    horizon = as_of + timedelta(days=within_days)
    rows = store.query_all(
        """
        SELECT id, customer_id, code, description, next_due_on
        FROM instruments
        WHERE status = 'active' AND next_due_on IS NOT NULL AND next_due_on <= ?
        ORDER BY next_due_on, code
        """,
        (horizon.isoformat(),),
    )
    result: list[DueInstrument] = []
    for row in rows:
        due = row_day(row, "next_due_on")
        result.append(
            DueInstrument(
                instrument_id=row_int(row, "id"),
                customer_id=row_int(row, "customer_id"),
                code=row_text(row, "code"),
                description=row_text(row, "description"),
                next_due_on=due,
                days_until_due=(due - as_of).days,
                overdue=due < as_of,
            )
        )
    return result


def never_calibrated(store: Store) -> list[int]:
    rows = store.query_all(
        "SELECT id FROM instruments"
        " WHERE status = 'active' AND last_calibrated_on IS NULL ORDER BY code"
    )
    return [row_int(row, "id") for row in rows]


def _validate_within(within_days: int) -> None:
    if within_days < 0:
        raise ValidationError(f"within_days must not be negative, got {within_days}")


class PromisedRisk(NamedTuple):
    job_id: int
    code: str
    status: JobStatus
    customer_code: str
    instrument_code: str
    technician_code: str | None
    promised_on: date
    days_until_promised: int
    overdue: bool


def promised_risk(store: Store, *, as_of: date, within_days: int = 7) -> list[PromisedRisk]:
    """Open jobs promised on or before the horizon, most urgent first.

    Jobs already past their promised date are included and flagged;
    completed and cancelled jobs never appear, and open jobs without a
    promised date are excluded rather than guessed at.
    """
    _validate_within(within_days)
    horizon = (as_of + timedelta(days=within_days)).isoformat()
    placeholders = ", ".join("?" for _ in OPEN_STATUSES)
    rows = store.query_all(
        f"""
        SELECT j.id, j.code, j.status, j.promised_on,
               c.code AS customer_code, i.code AS instrument_code,
               t.code AS technician_code,
               CAST(julianday(j.promised_on) - julianday(?) AS INTEGER) AS days_left
        FROM calibration_jobs j
        JOIN instruments i ON i.id = j.instrument_id
        JOIN customers c ON c.id = i.customer_id
        LEFT JOIN technicians t ON t.id = j.technician_id
        WHERE j.status IN ({placeholders})
          AND j.promised_on IS NOT NULL AND j.promised_on <= ?
        ORDER BY j.promised_on, j.code
        """,
        (as_of.isoformat(), *OPEN_STATUSES, horizon),
    )
    return [
        PromisedRisk(
            job_id=row_int(row, "id"),
            code=row_text(row, "code"),
            status=JobStatus(row_text(row, "status")),
            customer_code=row_text(row, "customer_code"),
            instrument_code=row_text(row, "instrument_code"),
            technician_code=(
                row_text(row, "technician_code") if row["technician_code"] is not None else None
            ),
            promised_on=row_day(row, "promised_on"),
            days_until_promised=row_int(row, "days_left"),
            overdue=row_int(row, "days_left") < 0,
        )
        for row in rows
    ]


class TechnicianWorkload(NamedTuple):
    technician_id: int
    code: str
    name: str
    active: bool
    open_jobs: int
    overdue_jobs: int
    unpromised_jobs: int
    next_promised_on: date | None


def technician_workload(
    store: Store, *, as_of: date, active_only: bool = False
) -> list[TechnicianWorkload]:
    """Open-job load per technician in one aggregate query.

    Technicians with no open jobs are included with zero counts so an
    idle technician is visible for assignment; ``active_only`` hides
    deactivated technicians. Busiest first, then by code.
    """
    placeholders = ", ".join("?" for _ in OPEN_STATUSES)
    rows = store.query_all(
        f"""
        SELECT t.id, t.code, t.name, t.active,
               COUNT(j.id) AS open_jobs,
               COALESCE(SUM(CASE WHEN j.promised_on IS NOT NULL
                                  AND j.promised_on < ? THEN 1 ELSE 0 END), 0)
                   AS overdue_jobs,
               COALESCE(SUM(CASE WHEN j.id IS NOT NULL
                                  AND j.promised_on IS NULL THEN 1 ELSE 0 END), 0)
                   AS unpromised_jobs,
               MIN(j.promised_on) AS next_promised_on
        FROM technicians t
        LEFT JOIN calibration_jobs j
               ON j.technician_id = t.id AND j.status IN ({placeholders})
        WHERE (? = 0 OR t.active = 1)
        GROUP BY t.id, t.code, t.name, t.active
        ORDER BY open_jobs DESC, overdue_jobs DESC, t.code
        """,
        (as_of.isoformat(), *OPEN_STATUSES, 1 if active_only else 0),
    )
    return [
        TechnicianWorkload(
            technician_id=row_int(row, "id"),
            code=row_text(row, "code"),
            name=row_text(row, "name"),
            active=bool(row["active"]),
            open_jobs=row_int(row, "open_jobs"),
            overdue_jobs=row_int(row, "overdue_jobs"),
            unpromised_jobs=row_int(row, "unpromised_jobs"),
            next_promised_on=row_optional_day(row, "next_promised_on"),
        )
        for row in rows
    ]


class StandardImpact(NamedTuple):
    standard_id: int
    code: str
    expires_on: date
    days_until_expiry: int
    expired: bool
    open_jobs: int
    earliest_promised_on: date | None


def expiring_standard_impact(
    store: Store, *, as_of: date, within_days: int = 30
) -> list[StandardImpact]:
    """Standards expiring by the horizon that open jobs still depend on.

    A standard with no open jobs is not an operational risk and is
    excluded; already-expired standards are included and flagged, since
    their open jobs cannot be completed against them.
    """
    _validate_within(within_days)
    horizon = (as_of + timedelta(days=within_days)).isoformat()
    placeholders = ", ".join("?" for _ in OPEN_STATUSES)
    rows = store.query_all(
        f"""
        SELECT s.id, s.code, s.expires_on,
               CAST(julianday(s.expires_on) - julianday(?) AS INTEGER) AS days_left,
               COUNT(j.id) AS open_jobs,
               MIN(j.promised_on) AS earliest_promised_on
        FROM reference_standards s
        JOIN calibration_jobs j
          ON j.standard_id = s.id AND j.status IN ({placeholders})
        WHERE s.active = 1 AND s.expires_on <= ?
        GROUP BY s.id, s.code, s.expires_on
        ORDER BY s.expires_on, s.code
        """,
        (as_of.isoformat(), *OPEN_STATUSES, horizon),
    )
    return [
        StandardImpact(
            standard_id=row_int(row, "id"),
            code=row_text(row, "code"),
            expires_on=row_day(row, "expires_on"),
            days_until_expiry=row_int(row, "days_left"),
            expired=row_int(row, "days_left") < 0,
            open_jobs=row_int(row, "open_jobs"),
            earliest_promised_on=row_optional_day(row, "earliest_promised_on"),
        )
        for row in rows
    ]


class OverdueEscalation(NamedTuple):
    job_id: int
    code: str
    status: JobStatus
    customer_code: str
    technician_code: str | None
    promised_on: date
    days_overdue: int
    level: str


def overdue_escalations(store: Store, *, as_of: date) -> list[OverdueEscalation]:
    """Open jobs past their promised date, worst first, with a level.

    Levels: ``warning`` up to a week late, ``escalated`` up to a month,
    ``critical`` beyond that. Unassigned overdue jobs are included with
    no technician code rather than hidden.
    """
    placeholders = ", ".join("?" for _ in OPEN_STATUSES)
    rows = store.query_all(
        f"""
        SELECT j.id, j.code, j.status, j.promised_on,
               c.code AS customer_code, t.code AS technician_code,
               CAST(julianday(?) - julianday(j.promised_on) AS INTEGER) AS days_overdue,
               CASE
                   WHEN julianday(?) - julianday(j.promised_on) > 30 THEN 'critical'
                   WHEN julianday(?) - julianday(j.promised_on) > 7 THEN 'escalated'
                   ELSE 'warning'
               END AS level
        FROM calibration_jobs j
        JOIN instruments i ON i.id = j.instrument_id
        JOIN customers c ON c.id = i.customer_id
        LEFT JOIN technicians t ON t.id = j.technician_id
        WHERE j.status IN ({placeholders})
          AND j.promised_on IS NOT NULL AND j.promised_on < ?
        ORDER BY days_overdue DESC, j.code
        """,
        (
            as_of.isoformat(),
            as_of.isoformat(),
            as_of.isoformat(),
            *OPEN_STATUSES,
            as_of.isoformat(),
        ),
    )
    return [
        OverdueEscalation(
            job_id=row_int(row, "id"),
            code=row_text(row, "code"),
            status=JobStatus(row_text(row, "status")),
            customer_code=row_text(row, "customer_code"),
            technician_code=(
                row_text(row, "technician_code") if row["technician_code"] is not None else None
            ),
            promised_on=row_day(row, "promised_on"),
            days_overdue=row_int(row, "days_overdue"),
            level=row_text(row, "level"),
        )
        for row in rows
    ]
