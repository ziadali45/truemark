"""Leave decisions and derived technician availability."""

from datetime import date, timedelta
from typing import NamedTuple

from truemark import records
from truemark.business_days import business_days_between, is_business_day
from truemark.errors import BlockedError
from truemark.roster import (
    LEAVE_COLUMNS,
    LEAVE_STATUSES,
    TechnicianLeave,
    get_leave,
    holiday_dates,
)
from truemark.store import Store
from truemark.technicians import get_technician, list_technicians


class Availability(NamedTuple):
    technician_id: int
    technician_code: str
    on: date
    available: bool
    reason: str


def list_leave(
    store: Store,
    *,
    technician_id: int | None = None,
    status: str | None = None,
    limit: int | None = None,
    offset: int = 0,
) -> list[TechnicianLeave]:
    records.validate_status("technician leave", status, LEAVE_STATUSES)
    return records.list_filtered(
        store,
        TechnicianLeave,
        "technician_leave",
        LEAVE_COLUMNS,
        [("technician_id", technician_id), ("status", status)],
        "starts_on, code",
        page=(limit, offset),
    )


def decide_leave(store: Store, *, actor: str, leave_id: int, decision: str) -> TechnicianLeave:
    if decision not in ("approved", "rejected", "cancelled"):
        raise BlockedError(f"leave decision must approve, reject or cancel, not {decision!r}")
    leave = get_leave(store, leave_id)
    if leave.status != "requested":
        raise BlockedError(f"leave {leave.code} is {leave.status}; only requested decides")
    if decision == "approved" and actor == leave.requested_by:
        raise BlockedError("leave cannot be approved by its requester")
    with store.mutation(actor) as actor:
        records.update_fields(
            store, "technician_leave", leave_id, {"status": decision, "decided_by": actor}
        )
        records.audit_change(
            store, actor, f"leave.{decision}", "technician_leave", leave_id, leave.code
        )
    return get_leave(store, leave_id)


def approved_leave_on(store: Store, technician_id: int, on: date) -> TechnicianLeave | None:
    row = store.query_one(
        f"SELECT {LEAVE_COLUMNS} FROM technician_leave WHERE technician_id = ?"
        " AND status = 'approved' AND starts_on <= ? AND ends_on >= ? ORDER BY starts_on",
        (technician_id, on.isoformat(), on.isoformat()),
    )
    return records.from_row(TechnicianLeave, row) if row is not None else None


def availability(store: Store, technician_id: int, *, on: date) -> Availability:
    technician = get_technician(store, technician_id)
    if not technician.active:
        return Availability(technician_id, technician.code, on, False, "inactive")
    if on in holiday_dates(store):
        return Availability(technician_id, technician.code, on, False, "lab holiday")
    if not is_business_day(on):
        return Availability(technician_id, technician.code, on, False, "weekend")
    leave = approved_leave_on(store, technician_id, on)
    if leave is not None:
        return Availability(technician_id, technician.code, on, False, f"leave {leave.code}")
    return Availability(technician_id, technician.code, on, True, "available")


def available_technicians(store: Store, *, on: date) -> list[Availability]:
    """Active technicians available on a day, in two queries total.

    Holidays and approved leave covering the day are loaded once
    for the whole roster instead of once per technician.
    """
    if on in holiday_dates(store) or not is_business_day(on):
        return []
    on_leave = {
        int(row["technician_id"])
        for row in store.query_all(
            "SELECT technician_id FROM technician_leave WHERE status = 'approved'"
            " AND starts_on <= ? AND ends_on >= ?",
            (on.isoformat(), on.isoformat()),
        )
    }
    return [
        Availability(technician.id, technician.code, on, True, "available")
        for technician in list_technicians(store, active_only=True)
        if technician.id not in on_leave
    ]


def leave_business_days(store: Store, leave: TechnicianLeave) -> int:
    before = leave.starts_on - timedelta(days=1)
    return business_days_between(before, leave.ends_on, holiday_dates(store))


def available_minutes(store: Store, technician_id: int, *, starts_on: date, ends_on: date) -> int:
    """Weekly capacity prorated over available business days in range.

    Holidays and the technician's approved leave are loaded once;
    the day loop is pure date arithmetic, no per-day queries.
    """
    technician = get_technician(store, technician_id)
    if not technician.active or ends_on < starts_on:
        return 0
    holidays = holiday_dates(store)
    leave_rows = store.query_all(
        "SELECT starts_on, ends_on FROM technician_leave WHERE technician_id = ?"
        " AND status = 'approved' AND ends_on >= ? AND starts_on <= ?",
        (technician_id, starts_on.isoformat(), ends_on.isoformat()),
    )
    leave_spans = [
        (date.fromisoformat(str(row["starts_on"])), date.fromisoformat(str(row["ends_on"])))
        for row in leave_rows
    ]
    days, day = 0, starts_on
    while day <= ends_on:
        on_leave = any(start <= day <= end for start, end in leave_spans)
        if is_business_day(day) and day not in holidays and not on_leave:
            days += 1
        day += timedelta(days=1)
    return technician.weekly_capacity_minutes * days // 5
