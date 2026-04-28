"""Equipment calibration history analytics across the fleet.

The timeline answers what happened to one instrument; this
module answers what the history means. Per instrument: how
often it actually comes back against its stated interval, how
its certificates split between pass and fail, and whether
jobs finish by their promised date. Across the fleet: how
much equipment is overdue or due inside the reminder
horizons, which instrument types carry the overdue load, and
where the longest silent gaps between calibrations hide.

Averages are reported with their counts, never alone: a mean
interval from two calibrations is a different claim from one
built on twenty, and the reader deserves to see which. Pass
rates count current and superseded certificates alike —
an amended certificate still records a measurement outcome —
but void certificates are excluded, because a voided result
was never a verdict on the instrument.
"""

from datetime import date
from itertools import pairwise
from typing import NamedTuple

from truemark.dates import parse_date
from truemark.instruments import get_instrument
from truemark.store import Store


class InstrumentStats(NamedTuple):
    instrument_id: int
    code: str
    instrument_type: str
    status: str
    jobs_total: int
    jobs_completed: int
    certificates: int
    passed: int
    failed: int
    pass_rate_pct: int | None
    mean_gap_days: int | None
    longest_gap_days: int | None
    on_time_pct: int | None
    last_calibrated_on: date | None
    next_due_on: date | None
    days_to_due: int | None


def _completion_days(store: Store, instrument_id: int) -> list[date]:
    rows = store.query_all(
        "SELECT completed_on FROM calibration_jobs"
        " WHERE instrument_id = ? AND completed_on IS NOT NULL"
        " ORDER BY completed_on, id",
        (instrument_id,),
    )
    return [date.fromisoformat(str(row["completed_on"])) for row in rows]


def _gaps(days: list[date]) -> list[int]:
    return [(later - earlier).days for earlier, later in pairwise(days)]


def instrument_stats(store: Store, instrument_id: int, *, as_of: str) -> InstrumentStats:
    """History position for one instrument as of a date."""
    on = parse_date("as_of", as_of)
    instrument = get_instrument(store, instrument_id)
    job_row = store.query_one(
        "SELECT COUNT(*) AS total,"
        " SUM(CASE WHEN completed_on IS NOT NULL THEN 1 ELSE 0 END) AS completed,"
        " SUM(CASE WHEN completed_on IS NOT NULL AND promised_on IS NOT NULL"
        " AND completed_on <= promised_on THEN 1 ELSE 0 END) AS on_time,"
        " SUM(CASE WHEN completed_on IS NOT NULL AND promised_on IS NOT NULL"
        " THEN 1 ELSE 0 END) AS promised"
        " FROM calibration_jobs WHERE instrument_id = ?",
        (instrument_id,),
    )
    cert_row = store.query_one(
        "SELECT COUNT(*) AS total,"
        " SUM(CASE WHEN result = 'pass' THEN 1 ELSE 0 END) AS passed,"
        " SUM(CASE WHEN result = 'fail' THEN 1 ELSE 0 END) AS failed"
        " FROM certificates c JOIN calibration_jobs j ON j.id = c.job_id"
        " WHERE j.instrument_id = ? AND c.status != 'void'",
        (instrument_id,),
    )
    gaps = _gaps(_completion_days(store, instrument_id))
    passed = int(cert_row["passed"] or 0) if cert_row is not None else 0
    failed = int(cert_row["failed"] or 0) if cert_row is not None else 0
    decided = passed + failed
    promised = int(job_row["promised"] or 0) if job_row is not None else 0
    on_time = int(job_row["on_time"] or 0) if job_row is not None else 0
    return InstrumentStats(
        instrument_id=instrument.id,
        code=instrument.code,
        instrument_type=instrument.instrument_type,
        status=instrument.status.value,
        jobs_total=int(job_row["total"]) if job_row is not None else 0,
        jobs_completed=int(job_row["completed"] or 0) if job_row is not None else 0,
        certificates=int(cert_row["total"]) if cert_row is not None else 0,
        passed=passed,
        failed=failed,
        pass_rate_pct=(100 * passed // decided) if decided else None,
        mean_gap_days=(sum(gaps) // len(gaps)) if gaps else None,
        longest_gap_days=max(gaps) if gaps else None,
        on_time_pct=(100 * on_time // promised) if promised else None,
        last_calibrated_on=instrument.last_calibrated_on,
        next_due_on=instrument.next_due_on,
        days_to_due=(instrument.next_due_on - on).days if instrument.next_due_on else None,
    )
