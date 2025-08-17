"""Environmental alarm events: acknowledgement, resolution, ageing.

An event is opened by rule evaluation (env_alarms) when sustained
readings breach a location's bounds. It stays live — open, then
acknowledged — until readings return inside the bounds (automatic
resolution) or a person resolves it manually with a note explaining
why the breach does not matter. At most one live event exists per
rule and location, enforced by a partial unique index, so a long
excursion is one ageing alarm rather than a flood of duplicates.
"""

from datetime import date
from typing import NamedTuple

from truemark.dates import parse_date
from truemark.errors import InvalidTransitionError, ValidationError
from truemark.records import audit_change, get_record, list_filtered, update_fields, validate_status
from truemark.store import Store
from truemark.validation import optional_choice, optional_text, require_text

EVENT_COLUMNS = (
    "id, rule_id, location, severity, status, opened_on, opened_reading_id, "
    "breach_count, detail, acknowledged_by, acknowledged_on, resolved_by, "
    "resolved_on, resolution, note"
)
STATUSES = ("open", "acknowledged", "resolved")
SEVERITIES = ("warning", "critical")


class AlarmEvent(NamedTuple):
    id: int
    rule_id: int
    location: str
    severity: str
    status: str
    opened_on: date
    opened_reading_id: int
    breach_count: int
    detail: str = ""
    acknowledged_by: str = ""
    acknowledged_on: date | None = None
    resolved_by: str = ""
    resolved_on: date | None = None
    resolution: str = ""
    note: str = ""

    @property
    def live(self) -> bool:
        return self.status in ("open", "acknowledged")


def get_event(store: Store, event_id: int) -> AlarmEvent:
    return get_record(store, AlarmEvent, "env_alarm_events", EVENT_COLUMNS, event_id, "alarm event")


def list_events(
    store: Store,
    *,
    status: str | None = None,
    location: str | None = None,
    severity: str | None = None,
    limit: int | None = None,
    offset: int = 0,
) -> list[AlarmEvent]:
    """Alarm history, newest first; filter by status, place or severity."""
    validate_status("alarm event", status, STATUSES)
    filters = [
        ("status", status),
        ("location", location),
        ("severity", optional_choice("severity", severity, SEVERITIES)),
    ]
    cols = EVENT_COLUMNS
    order = "opened_on DESC, id DESC"
    return list_filtered(
        store, AlarmEvent, "env_alarm_events", cols, filters, order, page=(limit, offset)
    )


def live_event(store: Store, rule_id: int, location: str) -> AlarmEvent | None:
    """The open or acknowledged event for a rule at a location, if any."""
    rows = list_events(store, location=location)
    for event in rows:
        if event.rule_id == rule_id and event.live:
            return event
    return None


def acknowledge_event(
    store: Store, *, actor: str, event_id: int, on: str, note: str | None = None
) -> AlarmEvent:
    """Acknowledge a live alarm: seen, owned, not yet resolved."""
    day = parse_date("on", on)
    note_text = optional_text("note", note)
    with store.mutation(actor) as actor:
        event = get_event(store, event_id)
        if event.status != "open":
            raise InvalidTransitionError(f"alarm event {event_id} is {event.status}, not open")
        if day < event.opened_on:
            raise ValidationError(f"acknowledged_on {day} is before opened_on {event.opened_on}")
        update_fields(
            store,
            "env_alarm_events",
            event_id,
            {
                "status": "acknowledged",
                "acknowledged_by": actor,
                "acknowledged_on": day.isoformat(),
                "note": note_text or event.note,
            },
        )
        detail = f"{event.location}:{event.severity} alarm acknowledged"
        audit_change(store, actor, "environment.alarm_ack", "env_alarm_event", event_id, detail)
    return get_event(store, event_id)


def resolve_event(store: Store, *, actor: str, event_id: int, on: str, note: str) -> AlarmEvent:
    """Manually resolve a live alarm; the note is the justification."""
    day = parse_date("on", on)
    note_text = require_text("note", note, max_length=500)
    with store.mutation(actor) as actor:
        event = get_event(store, event_id)
        if not event.live:
            raise InvalidTransitionError(f"alarm event {event_id} is already resolved")
        if day < event.opened_on:
            raise ValidationError(f"resolved_on {day} is before opened_on {event.opened_on}")
        update_fields(
            store,
            "env_alarm_events",
            event_id,
            {
                "status": "resolved",
                "resolved_by": actor,
                "resolved_on": day.isoformat(),
                "resolution": "manual",
                "note": note_text,
            },
        )
        detail = f"{event.location}:{event.severity} alarm resolved manually"
        audit_change(store, actor, "environment.alarm_resolve", "env_alarm_event", event_id, detail)
    return get_event(store, event_id)


class AlarmAgeing(NamedTuple):
    dimension: str
    bucket: str
    events: int
    oldest_opened_on: date | None


def _age_bucket(event: AlarmEvent, as_of: date) -> str:
    age = (as_of - event.opened_on).days
    if age <= 0:
        return "today"
    if age <= 7:
        return "1-7 days"
    return "8-30 days" if age <= 30 else "over 30 days"


def alarm_summary(store: Store, *, as_of: date) -> list[AlarmAgeing]:
    """Live alarms by severity, location and age, plus resolved total.

    Ageing is the point: a critical alarm open for a month is a
    different problem from one opened this morning, and the
    summary makes that visible without reading the whole history.
    """
    events = list_events(store)
    live = [event for event in events if event.live]
    rows: list[AlarmAgeing] = []

    def add(dimension: str, bucket: str, group: list[AlarmEvent]) -> None:
        oldest = min((event.opened_on for event in group), default=None)
        rows.append(AlarmAgeing(dimension, bucket, len(group), oldest))

    for severity in SEVERITIES:
        add("severity", severity, [e for e in live if e.severity == severity])
    for location in sorted({event.location for event in live}):
        add("location", location, [e for e in live if e.location == location])
    for bucket in ("today", "1-7 days", "8-30 days", "over 30 days"):
        add("age", bucket, [e for e in live if _age_bucket(e, as_of) == bucket])
    add("status", "resolved", [e for e in events if e.status == "resolved"])
    return rows
