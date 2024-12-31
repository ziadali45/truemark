"""Competency expiry watchlist and coverage matrix."""

from datetime import date
from typing import NamedTuple

from truemark.competencies import current_competency, list_competencies
from truemark.dates import parse_date
from truemark.errors import ValidationError
from truemark.store import Store
from truemark.technicians import get_technician, list_technicians


class ExpiringCompetency(NamedTuple):
    technician_code: str
    instrument_type: str
    level: int
    expires_on: date
    days_left: int


def expiring_competencies(
    store: Store, *, as_of: str, within_days: int = 90
) -> list[ExpiringCompetency]:
    """Current competencies expiring within the horizon, soonest first.

    Only the latest assessment per technician and type counts; a
    superseded assessment expiring soon is not a risk.
    """
    on = parse_date("as_of", as_of)
    if within_days < 0:
        raise ValidationError("within_days must not be negative")
    latest: dict[tuple[int, str], ExpiringCompetency] = {}
    for record in list_competencies(store):
        current = current_competency(store, record.technician_id, record.instrument_type, on=on)
        if current is None or current.id != record.id:
            continue
        days_left = (record.expires_on - on).days
        if days_left > within_days:
            continue
        latest[(record.technician_id, record.instrument_type)] = ExpiringCompetency(
            technician_code=get_technician(store, record.technician_id).code,
            instrument_type=record.instrument_type,
            level=record.level,
            expires_on=record.expires_on,
            days_left=days_left,
        )
    return sorted(latest.values(), key=lambda entry: (entry.days_left, entry.technician_code))


class MatrixRow(NamedTuple):
    technician_code: str
    instrument_type: str
    level: int | None
    expires_on: date | None


class CoverageGap(NamedTuple):
    instrument_type: str
    competent_technicians: int
    risk: str


def coverage_gaps(store: Store, *, as_of: str) -> list[CoverageGap]:
    """Instrument types with fewer than two currently competent staff.

    One competent technician is a single point of failure (leave,
    sickness); zero means work of that type cannot be assigned under
    the competency gate at all.
    """
    on = parse_date("as_of", as_of)
    types = sorted({record.instrument_type for record in list_competencies(store)})
    active = [technician for technician in list_technicians(store) if technician.active]
    gaps: list[CoverageGap] = []
    for instrument_type in types:
        count = sum(
            1
            for technician in active
            if current_competency(store, technician.id, instrument_type, on=on) is not None
        )
        if count >= 2:
            continue
        gaps.append(
            CoverageGap(
                instrument_type=instrument_type,
                competent_technicians=count,
                risk="uncovered" if count == 0 else "single_point_of_failure",
            )
        )
    return sorted(gaps, key=lambda gap: (gap.competent_technicians, gap.instrument_type))


class JobAtRisk(NamedTuple):
    job_code: str
    technician_code: str
    instrument_type: str
    competency_expires_on: date
    promised_on: date | None


def jobs_at_risk(store: Store, *, as_of: str) -> list[JobAtRisk]:
    """Open assigned jobs whose technician competency lapses first.

    A job is at risk when the technician's current competency for the
    instrument type expires before the promised date (or, with no
    promise, within 30 days of ``as_of``).
    """
    on = parse_date("as_of", as_of)
    rows = store.query_all(
        "SELECT j.code AS job_code, j.promised_on, j.technician_id,"
        " i.instrument_type FROM calibration_jobs j"
        " JOIN instruments i ON i.id = j.instrument_id"
        " WHERE j.technician_id IS NOT NULL"
        " AND j.status NOT IN ('completed', 'cancelled')"
        " ORDER BY j.promised_on, j.code"
    )
    at_risk: list[JobAtRisk] = []
    for row in rows:
        technician_id = int(row["technician_id"])
        instrument_type = str(row["instrument_type"])
        current = current_competency(store, technician_id, instrument_type, on=on)
        if current is None:
            continue
        promised = date.fromisoformat(str(row["promised_on"])) if row["promised_on"] else None
        horizon = promised if promised is not None else date.fromordinal(on.toordinal() + 30)
        if current.expires_on >= horizon:
            continue
        at_risk.append(
            JobAtRisk(
                job_code=str(row["job_code"]),
                technician_code=get_technician(store, technician_id).code,
                instrument_type=instrument_type,
                competency_expires_on=current.expires_on,
                promised_on=promised,
            )
        )
    return at_risk


def competency_matrix(store: Store, *, as_of: str) -> list[MatrixRow]:
    """Every active technician against every assessed instrument type."""
    on = parse_date("as_of", as_of)
    types = sorted({record.instrument_type for record in list_competencies(store)})
    rows: list[MatrixRow] = []
    for technician in list_technicians(store):
        if not technician.active:
            continue
        for instrument_type in types:
            current = current_competency(store, technician.id, instrument_type, on=on)
            rows.append(
                MatrixRow(
                    technician_code=technician.code,
                    instrument_type=instrument_type,
                    level=current.level if current else None,
                    expires_on=current.expires_on if current else None,
                )
            )
    return rows
