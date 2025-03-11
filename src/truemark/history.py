"""Instrument service history timeline.

Merges every dated fact about one instrument — calibration
jobs, certificates, custody movements, branch transfers and
customer notices — into one chronological story, with the
gaps between calibrations made explicit.
"""

from datetime import date
from itertools import pairwise
from typing import NamedTuple

from truemark.instruments import get_instrument
from truemark.store import Store


class HistoryEvent(NamedTuple):
    occurred_on: date
    kind: str
    reference: str
    detail: str


class CalibrationGap(NamedTuple):
    previous_on: date
    next_on: date
    gap_days: int
    interval_months: int
    late: bool


def _job_events(store: Store, instrument_id: int) -> list[HistoryEvent]:
    rows = store.query_all(
        "SELECT code, status, received_on, completed_on"
        " FROM calibration_jobs WHERE instrument_id = ? ORDER BY received_on",
        (instrument_id,),
    )
    events: list[HistoryEvent] = []
    for row in rows:
        events.append(
            HistoryEvent(
                date.fromisoformat(str(row["received_on"])),
                "job_received",
                str(row["code"]),
                f"status {row['status']}",
            )
        )
        if row["completed_on"] is not None:
            events.append(
                HistoryEvent(
                    date.fromisoformat(str(row["completed_on"])),
                    "job_completed",
                    str(row["code"]),
                    "calibration completed",
                )
            )
    return events


def _certificate_events(store: Store, instrument_id: int) -> list[HistoryEvent]:
    rows = store.query_all(
        "SELECT c.number, c.issued_on, c.result, c.status, c.next_due_on"
        " FROM certificates c JOIN calibration_jobs j ON j.id = c.job_id"
        " WHERE j.instrument_id = ? ORDER BY c.issued_on",
        (instrument_id,),
    )
    return [
        HistoryEvent(
            date.fromisoformat(str(row["issued_on"])),
            "certificate",
            str(row["number"]),
            f"{row['result']}, {row['status']}, next due {row['next_due_on']}",
        )
        for row in rows
    ]


def _custody_events(store: Store, instrument_id: int) -> list[HistoryEvent]:
    rows = store.query_all(
        "SELECT event_type, location, handled_by, condition, occurred_on"
        " FROM custody_events WHERE instrument_id = ? ORDER BY occurred_on",
        (instrument_id,),
    )
    return [
        HistoryEvent(
            date.fromisoformat(str(row["occurred_on"])),
            f"custody_{row['event_type']}",
            str(row["location"]),
            f"by {row['handled_by']}, condition {row['condition'] or 'unrecorded'}",
        )
        for row in rows
    ]


def _transfer_events(store: Store, instrument_id: int) -> list[HistoryEvent]:
    rows = store.query_all(
        "SELECT t.code, t.status, t.dispatched_on, t.received_on,"
        " origin.code AS origin_code, destination.code AS destination_code"
        " FROM branch_transfers t"
        " JOIN branches origin ON origin.id = t.from_branch_id"
        " JOIN branches destination ON destination.id = t.to_branch_id"
        " WHERE t.instrument_id = ? ORDER BY t.dispatched_on",
        (instrument_id,),
    )
    events: list[HistoryEvent] = []
    for row in rows:
        route = f"{row['origin_code']} to {row['destination_code']}"
        events.append(
            HistoryEvent(
                date.fromisoformat(str(row["dispatched_on"])),
                "transfer_dispatched",
                str(row["code"]),
                route,
            )
        )
        if row["received_on"] is not None:
            events.append(
                HistoryEvent(
                    date.fromisoformat(str(row["received_on"])),
                    "transfer_received",
                    str(row["code"]),
                    route,
                )
            )
    return events


def instrument_history(store: Store, instrument_id: int) -> list[HistoryEvent]:
    instrument = get_instrument(store, instrument_id)
    events = (
        _job_events(store, instrument.id)
        + _certificate_events(store, instrument.id)
        + _custody_events(store, instrument.id)
        + _transfer_events(store, instrument.id)
    )
    if instrument.last_calibrated_on is not None:
        events.append(
            HistoryEvent(
                instrument.last_calibrated_on,
                "last_calibration",
                instrument.code,
                f"next due {instrument.next_due_on or 'not scheduled'}",
            )
        )
    return sorted(events, key=lambda event: (event.occurred_on, event.kind, event.reference))


def calibration_gaps(store: Store, instrument_id: int) -> list[CalibrationGap]:
    """Gaps between completed calibrations vs the nominal interval."""
    instrument = get_instrument(store, instrument_id)
    rows = store.query_all(
        "SELECT completed_on FROM calibration_jobs"
        " WHERE instrument_id = ? AND completed_on IS NOT NULL"
        " ORDER BY completed_on",
        (instrument_id,),
    )
    dates = [date.fromisoformat(str(row["completed_on"])) for row in rows]
    gaps: list[CalibrationGap] = []
    for previous, following in pairwise(dates):
        gap_days = (following - previous).days
        nominal_days = instrument.interval_months * 30
        gaps.append(
            CalibrationGap(
                previous,
                following,
                gap_days,
                instrument.interval_months,
                gap_days > nominal_days + 31,
            )
        )
    return gaps
