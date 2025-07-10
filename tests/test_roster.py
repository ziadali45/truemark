"""Lab holidays, technician leave and derived availability."""

from datetime import date

import pytest

from helpers import ACTOR, make_technician
from truemark.errors import BlockedError, ConflictError, ValidationError
from truemark.roster import holiday_dates, list_holidays, record_holiday, request_leave
from truemark.roster_availability import (
    availability,
    available_minutes,
    available_technicians,
    decide_leave,
    leave_business_days,
    list_leave,
)
from truemark.store import Store


def test_holidays_and_leave_flow(store: Store) -> None:
    technician = make_technician(store)
    holiday = record_holiday(store, actor=ACTOR, holiday_on="2026-12-25", name="Lab closure")
    assert holiday.name == "Lab closure"
    with pytest.raises(ConflictError):
        record_holiday(store, actor=ACTOR, holiday_on="2026-12-25", name="Again")
    assert [row.holiday_on for row in list_holidays(store, year=2026)] == [date(2026, 12, 25)]
    assert holiday_dates(store) == frozenset({date(2026, 12, 25)})
    leave = request_leave(
        store,
        actor=ACTOR,
        code="LV-1",
        technician_id=technician.id,
        kind="annual",
        starts_on="2026-12-21",
        ends_on="2026-12-25",
    )
    assert leave.status == "requested"
    # Requested leave does not block availability yet.
    assert availability(store, technician.id, on=date(2026, 12, 21)).available
    with pytest.raises(BlockedError):
        decide_leave(store, actor=ACTOR, leave_id=leave.id, decision="approved")
    approved = decide_leave(store, actor="bob", leave_id=leave.id, decision="approved")
    assert approved.status == "approved" and approved.decided_by == "bob"
    blocked = availability(store, technician.id, on=date(2026, 12, 22))
    assert not blocked.available and blocked.reason == "leave LV-1"
    assert availability(store, technician.id, on=date(2026, 12, 25)).reason == "lab holiday"
    assert availability(store, technician.id, on=date(2026, 12, 26)).reason == "weekend"
    assert availability(store, technician.id, on=date(2026, 12, 28)).available
    assert available_technicians(store, on=date(2026, 12, 22)) == []
    assert [row.technician_code for row in available_technicians(store, on=date(2026, 12, 28))] == [
        "T01"
    ]
    # Mon-Fri leave with Friday a holiday: four business days.
    assert leave_business_days(store, approved) == 4
    assert (
        available_minutes(
            store, technician.id, starts_on=date(2026, 12, 21), ends_on=date(2026, 12, 25)
        )
        == 0
    )
    assert (
        available_minutes(
            store, technician.id, starts_on=date(2026, 12, 28), ends_on=date(2027, 1, 1)
        )
        == technician.weekly_capacity_minutes
    )
    assert [row.code for row in list_leave(store, status="approved")] == ["LV-1"]


def test_leave_validation(store: Store) -> None:
    technician = make_technician(store)
    with pytest.raises(ValidationError):
        request_leave(
            store,
            actor=ACTOR,
            code="LV-2",
            technician_id=technician.id,
            kind="annual",
            starts_on="2026-12-25",
            ends_on="2026-12-21",
        )
    leave = request_leave(
        store,
        actor=ACTOR,
        code="LV-2",
        technician_id=technician.id,
        kind="sick",
        starts_on="2026-12-21",
        ends_on="2026-12-22",
    )
    with pytest.raises(ConflictError):
        request_leave(
            store,
            actor=ACTOR,
            code="LV-3",
            technician_id=technician.id,
            kind="annual",
            starts_on="2026-12-22",
            ends_on="2026-12-23",
        )
    rejected = decide_leave(store, actor="bob", leave_id=leave.id, decision="rejected")
    assert rejected.status == "rejected"
    with pytest.raises(BlockedError):
        decide_leave(store, actor="bob", leave_id=leave.id, decision="approved")
    with pytest.raises(BlockedError):
        decide_leave(store, actor="bob", leave_id=leave.id, decision="maybe")
