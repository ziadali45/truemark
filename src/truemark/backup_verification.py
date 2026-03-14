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

from datetime import date, timedelta
from typing import NamedTuple

from truemark import records
from truemark.dates import parse_date
from truemark.errors import BlockedError, ConflictError, ValidationError
from truemark.store import Store
from truemark.validation import (
    optional_text,
    require_choice,
    require_code,
    require_non_negative_int,
    require_positive_int,
    require_text,
)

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


class DrillResult(NamedTuple):
    id: int
    schedule_id: int
    drilled_on: date
    outcome: str
    schema_version: int | None
    duration_minutes: int
    performed_by: str
    note: str


_DRILL_COLUMNS = (
    "id, schedule_id, drilled_on, outcome, schema_version, duration_minutes, performed_by, note"
)


def record_drill(
    store: Store,
    *,
    actor: str,
    schedule_id: int,
    drilled_on: str,
    outcome: str,
    schema_version: int | None = None,
    duration_minutes: int = 0,
    note: str | None = None,
) -> DrillResult:
    """Record one restore/verify drill against a schedule.

    One result per schedule per day: a second attempt the same
    day is a correction to discuss, not a second data point, so
    the day's outcome cannot be averaged away.
    """
    require_choice("outcome", outcome, DRILL_OUTCOMES)
    day = parse_date("drilled_on", drilled_on)
    minutes = require_non_negative_int("duration_minutes", duration_minutes)
    if schema_version is not None and schema_version < 1:
        raise ValidationError("schema_version must be positive")
    with store.mutation(actor) as actor:
        schedule = get_schedule(store, schedule_id)
        if not schedule.active:
            raise BlockedError(f"schedule {schedule.code} is inactive")
        if day < schedule.starts_on:
            raise ValidationError("drilled_on must not precede starts_on")
        clash = store.query_one(
            "SELECT id FROM backup_drill_results WHERE schedule_id = ? AND drilled_on = ?",
            (schedule_id, day.isoformat()),
        )
        if clash is not None:
            raise ConflictError(f"{schedule.code} already has a drill on {day.isoformat()}")
        drill_id = records.insert_fields(
            store,
            "backup_drill_results",
            {
                "schedule_id": schedule_id,
                "drilled_on": day.isoformat(),
                "outcome": outcome,
                "schema_version": schema_version,
                "duration_minutes": minutes,
                "performed_by": actor,
                "note": optional_text("note", note),
            },
        )
        detail = f"{schedule.code}:{outcome}"
        records.audit_change(
            store,
            actor,
            "backup_verification.drill",
            "backup_verification_schedule",
            schedule_id,
            detail,
        )
    args = (store, DrillResult, "backup_drill_results", _DRILL_COLUMNS)
    return records.get_record(*args, drill_id, "backup drill result")


def list_drills(
    store: Store,
    *,
    schedule_id: int | None = None,
    outcome: str | None = None,
    limit: int | None = None,
    offset: int = 0,
) -> list[DrillResult]:
    if outcome is not None:
        require_choice("outcome", outcome, DRILL_OUTCOMES)
    if schedule_id is not None:
        get_schedule(store, schedule_id)
    filters = [("schedule_id", schedule_id), ("outcome", outcome)]
    args = (store, DrillResult, "backup_drill_results", _DRILL_COLUMNS)
    return records.list_filtered(*args, filters, "drilled_on DESC, id DESC", (limit, offset))


class VerificationDue(NamedTuple):
    schedule_code: str
    label: str
    owner: str
    cadence_days: int
    last_passed_on: date | None
    last_outcome: str
    next_due_on: date
    days_overdue: int
    state: str


def verification_due(store: Store, *, as_of: str, due_soon_days: int = 7) -> list[VerificationDue]:
    """Every active schedule with its next proof date and state.

    The clock runs from the last passing drill; a failed or
    partial drill is visible in last_outcome but does not buy
    more time. Never-drilled schedules are due from their start
    date plus one cadence, then overdue like any other.
    """
    day = parse_date("as_of", as_of)
    horizon = require_non_negative_int("due_soon_days", due_soon_days)
    rows: list[VerificationDue] = []
    for schedule in list_schedules(store, active_only=True):
        drills = list_drills(store, schedule_id=schedule.id)
        passed = [drill.drilled_on for drill in drills if drill.outcome == "passed"]
        last_passed = max(passed) if passed else None
        anchor = last_passed if last_passed is not None else schedule.starts_on
        next_due = anchor + timedelta(days=schedule.cadence_days)
        overdue = max(0, (day - next_due).days)
        if last_passed is None and day > next_due:
            state = "never_drilled"
        elif day > next_due:
            state = "overdue"
        elif (next_due - day).days <= horizon:
            state = "due_soon"
        else:
            state = "ok"
        rows.append(
            VerificationDue(
                schedule_code=schedule.code,
                label=schedule.label,
                owner=schedule.owner,
                cadence_days=schedule.cadence_days,
                last_passed_on=last_passed,
                last_outcome=drills[0].outcome if drills else "",
                next_due_on=next_due,
                days_overdue=overdue,
                state=state,
            )
        )
    return sorted(rows, key=lambda row: (-row.days_overdue, row.next_due_on, row.schedule_code))


def overdue_alerts(store: Store, *, as_of: str) -> list[VerificationDue]:
    """Only the schedules needing action now, worst first."""
    return [
        row
        for row in verification_due(store, as_of=as_of)
        if row.state in ("overdue", "never_drilled")
    ]


class VerificationSummary(NamedTuple):
    state: str
    schedules: int
    worst_overdue_days: int


def verification_summary(store: Store, *, as_of: str) -> list[VerificationSummary]:
    """Counts per due state for the operations review."""
    due_rows = verification_due(store, as_of=as_of)
    return [
        VerificationSummary(
            state=state,
            schedules=sum(1 for row in due_rows if row.state == state),
            worst_overdue_days=max(
                (row.days_overdue for row in due_rows if row.state == state), default=0
            ),
        )
        for state in DUE_STATES
    ]
