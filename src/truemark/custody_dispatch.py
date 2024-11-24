"""Custody dispatch: check-out, transfers, and overdue returns."""

from datetime import date
from typing import NamedTuple

from truemark.custody import (
    CustodyEvent,
    CustodyEventType,
    latest_event,
    parse_condition,
    record_event,
)
from truemark.dates import parse_date
from truemark.errors import ConflictError, ValidationError
from truemark.instruments import get_instrument
from truemark.records import from_row
from truemark.store import Store
from truemark.validation import require_text


def _require_in_custody(store: Store, instrument_id: int, occurred: date) -> CustodyEvent:
    get_instrument(store, instrument_id)
    latest = latest_event(store, instrument_id)
    if latest is None or latest.event_type is CustodyEventType.CHECK_OUT:
        raise ConflictError("instrument is not in lab custody")
    if occurred < latest.occurred_on:
        raise ValidationError("event date is before the latest custody event")
    return latest


def check_out(
    store: Store,
    *,
    actor: str,
    instrument_id: int,
    occurred_on: str,
    condition: str = "good",
    location: str = "customer",
    notes: str = "",
) -> CustodyEvent:
    """Dispatch an instrument out of lab custody."""
    occurred = parse_date("occurred_on", occurred_on)
    parsed_condition = parse_condition(condition)
    location = require_text("location", location, max_length=100)
    with store.mutation(actor) as actor:
        latest = _require_in_custody(store, instrument_id, occurred)
        return record_event(
            store,
            actor=actor,
            instrument_id=instrument_id,
            job_id=latest.job_id,
            event_type=CustodyEventType.CHECK_OUT,
            condition=parsed_condition,
            location=location,
            notes=notes.strip(),
            expected_return_on=None,
            occurred_on=occurred,
        )


def transfer(
    store: Store,
    *,
    actor: str,
    instrument_id: int,
    occurred_on: str,
    location: str,
    notes: str = "",
) -> CustodyEvent:
    """Move an instrument between locations while staying in custody."""
    occurred = parse_date("occurred_on", occurred_on)
    location = require_text("location", location, max_length=100)
    with store.mutation(actor) as actor:
        latest = _require_in_custody(store, instrument_id, occurred)
        if location == latest.location:
            raise ConflictError(f"instrument is already at {location}")
        return record_event(
            store,
            actor=actor,
            instrument_id=instrument_id,
            job_id=latest.job_id,
            event_type=CustodyEventType.TRANSFER,
            condition=None,
            location=location,
            notes=notes.strip(),
            expected_return_on=latest.expected_return_on,
            occurred_on=occurred,
        )


class OverdueReturn(NamedTuple):
    instrument_id: int
    instrument_code: str
    customer_code: str
    location: str
    checked_in_on: date
    expected_return_on: date
    days_overdue: int


def overdue_returns(store: Store, *, as_of: str) -> list[OverdueReturn]:
    """Instruments in custody past their promised return date."""
    day = parse_date("as_of", as_of)
    rows = store.query_all(
        """
        SELECT latest.instrument_id, i.code AS instrument_code,
               c.code AS customer_code, latest.location,
               latest.occurred_on AS checked_in_on,
               latest.expected_return_on,
               CAST(julianday(?) - julianday(latest.expected_return_on) AS INTEGER)
                   AS days_overdue
        FROM custody_events latest
        JOIN instruments i ON i.id = latest.instrument_id
        JOIN customers c ON c.id = i.customer_id
        WHERE latest.event_type != 'check_out'
          AND latest.expected_return_on IS NOT NULL
          AND latest.expected_return_on < ?
          AND latest.id = (
              SELECT id FROM custody_events
              WHERE instrument_id = latest.instrument_id
              ORDER BY occurred_on DESC, id DESC LIMIT 1
          )
        ORDER BY latest.expected_return_on, i.code
        """,
        (day.isoformat(), day.isoformat()),
    )
    return [from_row(OverdueReturn, row) for row in rows]
