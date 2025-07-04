"""Lab holidays and technician leave for capacity planning.

Availability is derived: business day, not a holiday, and no
approved leave covering it. Requested leave blocks nothing yet.
"""

from datetime import date
from typing import NamedTuple

from truemark import records
from truemark.dates import parse_date
from truemark.errors import BlockedError, ConflictError, ValidationError
from truemark.store import Store
from truemark.technicians import get_technician
from truemark.validation import optional_text, require_choice, require_code, require_text

LEAVE_KINDS = ("annual", "sick", "training", "other")
LEAVE_STATUSES = ("requested", "approved", "rejected", "cancelled")


class LabHoliday(NamedTuple):
    id: int
    holiday_on: date
    name: str
    recorded_by: str


class TechnicianLeave(NamedTuple):
    id: int
    code: str
    technician_id: int
    kind: str
    starts_on: date
    ends_on: date
    status: str
    requested_by: str
    decided_by: str
    note: str


HOLIDAY_COLUMNS = "id, holiday_on, name, recorded_by"
LEAVE_COLUMNS = (
    "id, code, technician_id, kind, starts_on, ends_on, status, requested_by, decided_by, note"
)


def record_holiday(store: Store, *, actor: str, holiday_on: str, name: str) -> LabHoliday:
    day = parse_date("holiday_on", holiday_on)
    cleaned = require_text("name", name)
    with store.mutation(actor) as actor:
        existing = store.query_one(
            "SELECT id FROM lab_holidays WHERE holiday_on = ?", (day.isoformat(),)
        )
        if existing is not None:
            raise ConflictError(f"{day} is already a lab holiday")
        holiday_id = records.insert_fields(
            store,
            "lab_holidays",
            {"holiday_on": day.isoformat(), "name": cleaned, "recorded_by": actor},
        )
        records.audit_change(
            store, actor, "holiday.record", "lab_holiday", holiday_id, day.isoformat()
        )
    return records.get_record(
        store, LabHoliday, "lab_holidays", HOLIDAY_COLUMNS, holiday_id, "lab holiday"
    )


def list_holidays(
    store: Store, *, year: int | None = None, limit: int | None = None, offset: int = 0
) -> list[LabHoliday]:
    sql = f"SELECT {HOLIDAY_COLUMNS} FROM lab_holidays"
    params: list[str] = []
    if year is not None:
        sql += " WHERE substr(holiday_on, 1, 4) = ?"
        params.append(f"{year:04d}")
    paged, page_params = records.page_sql(
        sql + " ORDER BY holiday_on", params, limit=limit, offset=offset
    )
    return [records.from_row(LabHoliday, row) for row in store.query_all(paged, page_params)]


def holiday_dates(store: Store) -> frozenset[date]:
    rows = store.query_all("SELECT holiday_on FROM lab_holidays", ())
    return frozenset(date.fromisoformat(str(row["holiday_on"])) for row in rows)


def request_leave(
    store: Store,
    *,
    actor: str,
    code: str,
    technician_id: int,
    kind: str,
    starts_on: str,
    ends_on: str,
    note: str | None = None,
) -> TechnicianLeave:
    cleaned = require_code("code", code)
    kind = require_choice("kind", kind, LEAVE_KINDS)
    starts = parse_date("starts_on", starts_on)
    ends = parse_date("ends_on", ends_on)
    if ends < starts:
        raise ValidationError(f"ends_on {ends} is before starts_on {starts}")
    with store.mutation(actor) as actor:
        technician = get_technician(store, technician_id)
        if not technician.active:
            raise BlockedError(f"technician {technician.code} is inactive")
        overlap = store.query_one(
            "SELECT code FROM technician_leave WHERE technician_id = ?"
            " AND status IN ('requested', 'approved')"
            " AND starts_on <= ? AND ends_on >= ?",
            (technician_id, ends.isoformat(), starts.isoformat()),
        )
        if overlap is not None:
            raise ConflictError(f"leave overlaps {overlap['code']}")
        leave_id = records.create_coded(
            store,
            actor,
            "technician_leave",
            "technician leave",
            "technician_leave",
            cleaned,
            {
                "technician_id": technician_id,
                "kind": kind,
                "starts_on": starts.isoformat(),
                "ends_on": ends.isoformat(),
                "requested_by": actor,
                "note": optional_text("note", note),
            },
            audit_action="leave.request",
        )
    return get_leave(store, leave_id)


def get_leave(store: Store, leave_id: int) -> TechnicianLeave:
    return records.get_record(
        store, TechnicianLeave, "technician_leave", LEAVE_COLUMNS, leave_id, "technician leave"
    )
