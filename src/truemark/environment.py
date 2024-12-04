"""Environmental condition readings for the laboratory.

Calibration results are only meaningful inside the conditions the
procedure assumes (see environment_limits). Readings are recorded per
location with exact Decimal temperature and humidity, and the latest
reading on or before a day is what a completion is judged against.
"""

from datetime import date
from decimal import Decimal
from typing import NamedTuple

from truemark.dates import parse_date
from truemark.errors import ValidationError
from truemark.records import audit_change, from_row, list_records, require_row
from truemark.store import Store
from truemark.validation import decimal_text, optional_text, parse_decimal, require_text

_COLUMNS = "id, location, temperature_c, humidity_pct, recorded_on, recorded_by, notes"


class EnvironmentReading(NamedTuple):
    id: int
    location: str
    temperature_c: Decimal
    humidity_pct: Decimal
    recorded_on: date
    recorded_by: str
    notes: str = ""


def bounded(field: str, value: str, low: Decimal, high: Decimal) -> Decimal:
    number = parse_decimal(field, value)
    if not low <= number <= high:
        raise ValidationError(f"{field} must be between {low} and {high}, got {number}")
    return number


def record_reading(
    store: Store,
    *,
    actor: str,
    location: str,
    temperature_c: str,
    humidity_pct: str,
    recorded_on: str,
    notes: str | None = None,
) -> EnvironmentReading:
    location = require_text("location", location, max_length=100)
    temperature = bounded("temperature_c", temperature_c, Decimal(-50), Decimal(80))
    humidity = bounded("humidity_pct", humidity_pct, Decimal(0), Decimal(100))
    day = parse_date("recorded_on", recorded_on)
    note_text = optional_text("notes", notes, max_length=500)
    with store.mutation(actor) as actor:
        reading_id = store.insert(
            "INSERT INTO environment_readings (location, temperature_c, humidity_pct,"
            " recorded_on, recorded_by, notes) VALUES (?, ?, ?, ?, ?, ?)",
            (
                location,
                decimal_text(temperature),
                decimal_text(humidity),
                day.isoformat(),
                actor,
                note_text,
            ),
        )
        audit_change(
            store,
            actor,
            "environment.record",
            "environment_reading",
            reading_id,
            f"{location}:{temperature}C:{humidity}%",
        )
    row = require_row(
        store,
        f"SELECT {_COLUMNS} FROM environment_readings WHERE id = ?",
        (reading_id,),
        f"environment reading not found: {reading_id}",
    )
    return from_row(EnvironmentReading, row)


def latest_reading(
    store: Store, *, location: str | None = None, on_or_before: date | None = None
) -> EnvironmentReading | None:
    """Most recent reading, optionally for one location by a given day."""
    rows = list_records(
        store,
        EnvironmentReading,
        f"SELECT {_COLUMNS} FROM environment_readings"
        " WHERE (? IS NULL OR location = ?)"
        " AND (? IS NULL OR recorded_on <= ?)"
        " ORDER BY recorded_on DESC, id DESC LIMIT 1",
        (
            location,
            location,
            on_or_before.isoformat() if on_or_before else None,
            on_or_before.isoformat() if on_or_before else None,
        ),
    )
    return rows[0] if rows else None


def list_readings(
    store: Store, *, location: str | None = None, limit: int = 50
) -> list[EnvironmentReading]:
    if limit < 1:
        raise ValidationError("limit must be at least 1")
    return list_records(
        store,
        EnvironmentReading,
        f"SELECT {_COLUMNS} FROM environment_readings"
        " WHERE (? IS NULL OR location = ?) ORDER BY recorded_on DESC, id DESC LIMIT ?",
        (location, location, limit),
    )
