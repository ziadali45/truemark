"""Register reports: standard usage, histories, timelines and registers.

These are the listings an auditor asks for, each in one set-based query
with the related codes joined in rather than stitched together by the
caller.
"""

from datetime import date
from typing import NamedTuple

from truemark.instruments import get_instrument
from truemark.records import row_day as _day
from truemark.records import row_int as _count
from truemark.records import row_optional_day
from truemark.records import row_text as _text
from truemark.store import Store


class StandardUsage(NamedTuple):
    standard_id: int
    code: str
    active: bool
    expires_on: date
    jobs: int
    open_jobs: int
    completed_jobs: int
    certificates: int
    last_used_on: date | None


def standard_usage(store: Store) -> list[StandardUsage]:
    """How much work each reference standard has supported.

    Standards never used appear with zero counts, which is how an
    unused or newly registered standard is spotted. Most used first.
    """
    rows = store.query_all(
        """
        SELECT s.id, s.code, s.active, s.expires_on,
               COUNT(DISTINCT j.id) AS jobs,
               COUNT(DISTINCT CASE WHEN j.status NOT IN ('completed', 'cancelled')
                                   THEN j.id END) AS open_jobs,
               COUNT(DISTINCT CASE WHEN j.status = 'completed' THEN j.id END)
                   AS completed_jobs,
               COUNT(DISTINCT cert.id) AS certificates,
               MAX(j.received_on) AS last_used_on
        FROM reference_standards s
        LEFT JOIN calibration_jobs j ON j.standard_id = s.id
        LEFT JOIN certificates cert ON cert.job_id = j.id
        GROUP BY s.id, s.code, s.active, s.expires_on
        ORDER BY jobs DESC, s.code
        """
    )
    return [
        StandardUsage(
            standard_id=_count(row, "id"),
            code=_text(row, "code"),
            active=bool(row["active"]),
            expires_on=_day(row, "expires_on"),
            jobs=_count(row, "jobs"),
            open_jobs=_count(row, "open_jobs"),
            completed_jobs=_count(row, "completed_jobs"),
            certificates=_count(row, "certificates"),
            last_used_on=row_optional_day(row, "last_used_on"),
        )
        for row in rows
    ]


class InstrumentHistoryEntry(NamedTuple):
    job_code: str
    status: str
    received_on: date
    promised_on: date | None
    completed_on: date | None
    technician_code: str
    standard_code: str
    certificate_number: str
    certificate_result: str
    price_cents: int


def instrument_history(store: Store, *, instrument_id: int) -> list[InstrumentHistoryEntry]:
    """Every calibration job for one instrument, newest first.

    Certificate and assignment codes are blank when a job has not
    reached that stage, so the timeline shows gaps honestly rather
    than dropping unfinished work. Unknown instruments are refused.
    """
    get_instrument(store, instrument_id)
    rows = store.query_all(
        """
        SELECT j.code AS job_code, j.status, j.received_on, j.promised_on,
               j.completed_on, COALESCE(t.code, '') AS technician_code,
               COALESCE(s.code, '') AS standard_code,
               COALESCE(cert.number, '') AS certificate_number,
               COALESCE(cert.result, '') AS certificate_result,
               j.price_cents
        FROM calibration_jobs j
        LEFT JOIN technicians t ON t.id = j.technician_id
        LEFT JOIN reference_standards s ON s.id = j.standard_id
        LEFT JOIN certificates cert ON cert.job_id = j.id
        WHERE j.instrument_id = ?
        ORDER BY j.received_on DESC, j.id DESC
        """,
        (instrument_id,),
    )
    return [
        InstrumentHistoryEntry(
            job_code=_text(row, "job_code"),
            status=_text(row, "status"),
            received_on=_day(row, "received_on"),
            promised_on=row_optional_day(row, "promised_on"),
            completed_on=row_optional_day(row, "completed_on"),
            technician_code=_text(row, "technician_code"),
            standard_code=_text(row, "standard_code"),
            certificate_number=_text(row, "certificate_number"),
            certificate_result=_text(row, "certificate_result"),
            price_cents=_count(row, "price_cents"),
        )
        for row in rows
    ]
