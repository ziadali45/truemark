"""Measurement drift history over an instrument's calibrations.

Each completed job contributes its as-found deviation (reading minus
nominal) per point label. Summaries and the watchlist live in
drift_watchlist; all arithmetic is Decimal.
"""

from datetime import date
from decimal import Decimal
from typing import NamedTuple

from truemark.instruments import get_instrument
from truemark.records import list_records
from truemark.store import Store


class DriftReading(NamedTuple):
    job_code: str
    completed_on: date
    label: str
    nominal: Decimal
    unit: str
    as_found_deviation: Decimal
    as_left_deviation: Decimal | None
    tolerance_plus: Decimal
    tolerance_minus: Decimal


class DriftSummary(NamedTuple):
    instrument_id: int
    instrument_code: str
    label: str
    nominal: Decimal
    unit: str
    readings: int
    first_on: date
    last_on: date
    first_deviation: Decimal
    last_deviation: Decimal
    drift_per_month: Decimal | None
    mean_deviation: Decimal
    stdev_deviation: Decimal
    out_of_control: int
    months_to_breach: Decimal | None


class _RawReading(NamedTuple):
    job_code: str
    completed_on: date
    label: str
    nominal: Decimal
    unit: str
    as_found: Decimal
    as_left: Decimal | None
    tolerance_plus: Decimal
    tolerance_minus: Decimal


def point_history(
    store: Store, instrument_id: int, *, label: str | None = None
) -> list[DriftReading]:
    """As-found deviations for one instrument, oldest first."""
    get_instrument(store, instrument_id)
    rows = list_records(
        store,
        _RawReading,
        """
        SELECT j.code AS job_code, j.completed_on, mp.label, mp.nominal,
               mp.unit, mp.as_found, mp.as_left,
               mp.tolerance_plus, mp.tolerance_minus
        FROM measurement_points mp
        JOIN calibration_jobs j ON j.id = mp.job_id
        WHERE j.instrument_id = ? AND j.status = 'completed'
          AND j.completed_on IS NOT NULL AND mp.as_found IS NOT NULL
          AND (? IS NULL OR mp.label = ?)
        ORDER BY j.completed_on, j.id, mp.label
        """,
        (instrument_id, label, label),
    )
    return [
        DriftReading(
            job_code=row.job_code,
            completed_on=row.completed_on,
            label=row.label,
            nominal=row.nominal,
            unit=row.unit,
            as_found_deviation=row.as_found - row.nominal,
            as_left_deviation=(row.as_left - row.nominal) if row.as_left is not None else None,
            tolerance_plus=row.tolerance_plus,
            tolerance_minus=row.tolerance_minus,
        )
        for row in rows
    ]
