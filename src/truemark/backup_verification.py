"""Backup verification scheduling and drill tracking.

A backup nobody has restored is a hope, not a control. Each
schedule names where a backup lives, how often it must be
proven, and who owns proving it. Drill results record what
actually happened when someone restored or verified that
backup: passed, failed, or partial. The due report derives
the next proof date from the last passing drill, so a failed
drill never resets the clock, and schedules never drilled
surface as overdue from their start date.
"""

from datetime import date
from typing import NamedTuple

from truemark import records
from truemark.dates import parse_date
from truemark.store import Store
from truemark.validation import optional_text, require_code, require_positive_int, require_text

DRILL_OUTCOMES = ("passed", "failed", "partial")
DUE_STATES = ("ok", "due_soon", "overdue", "never_drilled")


class VerificationSchedule(NamedTuple):
    id: int
    code: str
    label: str
    location: str
    cadence_days: int
    owner: str
    starts_on: date
    active: bool
    created_by: str
    note: str


_SCHEDULE_COLUMNS = (
    "id, code, label, location, cadence_days, owner, starts_on, active, created_by, note"
)


def get_schedule(store: Store, schedule_id: int) -> VerificationSchedule:
    args = (store, VerificationSchedule, "backup_verification_schedules", _SCHEDULE_COLUMNS)
    return records.get_record(*args, schedule_id, "backup verification schedule")


def create_schedule(
    store: Store,
    *,
    actor: str,
    code: str,
    label: str,
    location: str,
    cadence_days: int,
    starts_on: str,
    owner: str | None = None,
    note: str | None = None,
) -> VerificationSchedule:
    """Schedule recurring proof for one backup location."""
    cleaned = require_code("code", code)
    cadence = require_positive_int("cadence_days", cadence_days, maximum=365)
    starts = parse_date("starts_on", starts_on)
    with store.mutation(actor) as actor:
        schedule_id = records.create_coded(
            store,
            actor,
            "backup_verification_schedules",
            "backup verification schedule",
            "backup_verification_schedule",
            cleaned,
            {
                "label": require_text("label", label, max_length=160),
                "location": require_text("location", location, max_length=300),
                "cadence_days": cadence,
                "owner": optional_text("owner", owner, max_length=100) or actor,
                "starts_on": starts.isoformat(),
                "created_by": actor,
                "note": optional_text("note", note),
            },
        )
    return get_schedule(store, schedule_id)


def list_schedules(
    store: Store, *, active_only: bool = False, limit: int | None = None, offset: int = 0
) -> list[VerificationSchedule]:
    filters = [("active", 1 if active_only else None)]
    args = (store, VerificationSchedule, "backup_verification_schedules", _SCHEDULE_COLUMNS)
    return records.list_filtered(*args, filters, "starts_on, code", (limit, offset))


def deactivate_schedule(store: Store, *, actor: str, schedule_id: int) -> VerificationSchedule:
    """Retire a schedule; its drill history stays on record."""
    with store.mutation(actor) as actor:
        schedule = get_schedule(store, schedule_id)
        records.flip_active(
            store,
            actor=actor,
            table="backup_verification_schedules",
            entity_type="backup_verification_schedule",
            entity_id=schedule_id,
            code=schedule.code,
            current=schedule.active,
            active=False,
            action="backup_verification_schedule.deactivate",
        )
    return get_schedule(store, schedule_id)
