"""Due-date scheduling queries over instruments and open jobs."""

from dataclasses import dataclass
from datetime import date, timedelta

from truemark.errors import ValidationError
from truemark.specs import JobStatus
from truemark.store import Store

OPEN_STATUSES = ("received", "scheduled", "in_progress", "on_hold", "awaiting_review")


@dataclass(frozen=True)
class DueInstrument:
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
        due = date.fromisoformat(str(row["next_due_on"]))
        result.append(
            DueInstrument(
                instrument_id=int(row["id"]),
                customer_id=int(row["customer_id"]),
                code=str(row["code"]),
                description=str(row["description"]),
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
    return [int(row["id"]) for row in rows]


def _validate_within(within_days: int) -> None:
    if within_days < 0:
        raise ValidationError(f"within_days must not be negative, got {within_days}")


@dataclass(frozen=True)
class PromisedRisk:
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
            job_id=int(row["id"]),
            code=str(row["code"]),
            status=JobStatus(str(row["status"])),
            customer_code=str(row["customer_code"]),
            instrument_code=str(row["instrument_code"]),
            technician_code=(
                str(row["technician_code"]) if row["technician_code"] is not None else None
            ),
            promised_on=date.fromisoformat(str(row["promised_on"])),
            days_until_promised=int(row["days_left"]),
            overdue=int(row["days_left"]) < 0,
        )
        for row in rows
    ]
