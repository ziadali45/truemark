"""Instrument custody: receiving instruments into the lab.

Custody is an append-only event log per instrument. The current
custody state is derived from the latest event, never stored, so the
history and the present cannot disagree. Condition is recorded on
receipt and dispatch; damage without notes is refused, because an
undocumented damage note discovered later helps nobody. Dispatch
(check-out, transfers, overdue returns) lives in custody_dispatch.
"""

from datetime import date
from enum import Enum
from typing import NamedTuple

from truemark.errors import ValidationError
from truemark.instruments import get_instrument
from truemark.records import from_row
from truemark.store import Store


class CustodyEventType(str, Enum):
    CHECK_IN = "check_in"
    CHECK_OUT = "check_out"
    TRANSFER = "transfer"


class Condition(str, Enum):
    GOOD = "good"
    WORN = "worn"
    DAMAGED = "damaged"


class CustodyEvent(NamedTuple):
    id: int
    instrument_id: int
    job_id: int | None
    event_type: CustodyEventType
    condition: str
    location: str
    handled_by: str
    notes: str
    expected_return_on: date | None
    occurred_on: date


_COLUMNS = (
    "id, instrument_id, job_id, event_type, condition, location, handled_by, notes, "
    "expected_return_on, occurred_on"
)


def parse_condition(value: str) -> Condition:
    try:
        return Condition(value)
    except ValueError:
        choices = ", ".join(item.value for item in Condition)
        raise ValidationError(f"condition must be one of: {choices}") from None


def latest_event(store: Store, instrument_id: int) -> CustodyEvent | None:
    row = store.query_one(
        f"SELECT {_COLUMNS} FROM custody_events WHERE instrument_id = ?"
        " ORDER BY occurred_on DESC, id DESC LIMIT 1",
        (instrument_id,),
    )
    return from_row(CustodyEvent, row) if row is not None else None


def current_custody(store: Store, instrument_id: int) -> CustodyEvent | None:
    """Latest custody event for an instrument, or None if never handled."""
    get_instrument(store, instrument_id)
    return latest_event(store, instrument_id)


def custody_history(store: Store, instrument_id: int, *, limit: int = 100) -> list[CustodyEvent]:
    get_instrument(store, instrument_id)
    if limit < 1:
        raise ValidationError("limit must be at least 1")
    rows = store.query_all(
        f"SELECT {_COLUMNS} FROM custody_events WHERE instrument_id = ?"
        " ORDER BY occurred_on, id LIMIT ?",
        (instrument_id, limit),
    )
    return [from_row(CustodyEvent, row) for row in rows]


def record_event(
    store: Store,
    *,
    actor: str,
    instrument_id: int,
    job_id: int | None,
    event_type: CustodyEventType,
    condition: Condition | None,
    location: str,
    notes: str,
    expected_return_on: date | None,
    occurred_on: date,
) -> CustodyEvent:
    if condition is Condition.DAMAGED and not notes:
        raise ValidationError("damaged condition requires notes describing the damage")
    event_id = store.insert(
        "INSERT INTO custody_events (instrument_id, job_id, event_type, condition,"
        " location, handled_by, notes, expected_return_on, occurred_on)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            instrument_id,
            job_id,
            event_type.value,
            condition.value if condition else "",
            location,
            actor,
            notes,
            expected_return_on.isoformat() if expected_return_on else None,
            occurred_on.isoformat(),
        ),
    )
    store.audit(
        actor=actor,
        action=f"custody.{event_type.value}",
        entity_type="instrument",
        entity_id=instrument_id,
        detail=location,
    )
    row = store.query_one(f"SELECT {_COLUMNS} FROM custody_events WHERE id = ?", (event_id,))
    if row is None:  # pragma: no cover - insert just succeeded
        raise ValidationError("custody event vanished after insert")
    return from_row(CustodyEvent, row)
