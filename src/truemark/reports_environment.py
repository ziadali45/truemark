"""Environmental reports: per-location summary and condition history.

Averages are exact Decimal means of the recorded values, rounded to
two places for reporting; minima and maxima are the recorded values
themselves, never float approximations.
"""

from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import NamedTuple

from truemark.environment import EnvironmentReading
from truemark.records import list_records
from truemark.reports_common import validate_range
from truemark.store import Store

_COLUMNS = "id, location, temperature_c, humidity_pct, recorded_on, recorded_by, notes"


class LocationSummary(NamedTuple):
    location: str
    readings: int
    temperature_min_c: Decimal
    temperature_max_c: Decimal
    temperature_avg_c: Decimal
    humidity_min_pct: Decimal
    humidity_max_pct: Decimal
    humidity_avg_pct: Decimal
    last_recorded_on: date


def _average(values: list[Decimal]) -> Decimal:
    return (sum(values, Decimal(0)) / len(values)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def environment_summary(store: Store) -> list[LocationSummary]:
    """Reading counts and temperature/humidity shape per location."""
    readings = list_records(
        store,
        EnvironmentReading,
        f"SELECT {_COLUMNS} FROM environment_readings ORDER BY location, recorded_on, id",
    )
    by_location: dict[str, list[EnvironmentReading]] = {}
    for reading in readings:
        by_location.setdefault(reading.location, []).append(reading)
    summaries: list[LocationSummary] = []
    for location in sorted(by_location):
        group = by_location[location]
        temperatures = [reading.temperature_c for reading in group]
        humidities = [reading.humidity_pct for reading in group]
        summaries.append(
            LocationSummary(
                location=location,
                readings=len(group),
                temperature_min_c=min(temperatures),
                temperature_max_c=max(temperatures),
                temperature_avg_c=_average(temperatures),
                humidity_min_pct=min(humidities),
                humidity_max_pct=max(humidities),
                humidity_avg_pct=_average(humidities),
                last_recorded_on=max(reading.recorded_on for reading in group),
            )
        )
    return summaries


def condition_history(
    store: Store, *, start: date, end: date, location: str | None = None
) -> list[EnvironmentReading]:
    """Readings in a date range, oldest first, for compliance review."""
    validate_range(start, end)
    return list_records(
        store,
        EnvironmentReading,
        f"SELECT {_COLUMNS} FROM environment_readings"
        " WHERE recorded_on >= ? AND recorded_on <= ?"
        " AND (? IS NULL OR location = ?) ORDER BY recorded_on, id",
        (start.isoformat(), end.isoformat(), location, location),
    )
