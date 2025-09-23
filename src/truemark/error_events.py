"""Structured error tracking: typed CLI failures, kept in the database.

Every ``TruemarkError`` the CLI reports is recorded here with its
stable code, the command that raised it, the actor named on the
command line (possibly blank or unregistered — that is often the
error itself, so recording never goes through the actor registry)
and the exit code returned. The log is local operational evidence:
which refusals operators actually hit, and how often. Retention is
explicit through :func:`prune_error_events`; nothing expires silently.
"""

from datetime import date, datetime, timezone
from typing import NamedTuple

from truemark.dates import parse_date
from truemark.errors import ValidationError
from truemark.records import get_record, insert_fields, list_page
from truemark.store import Store
from truemark.validation import optional_text, require_text

_COLUMNS = "id, code, command, message, actor, exit_code, occurred_at"
_MAX_MESSAGE = 500


class ErrorEvent(NamedTuple):
    id: int
    code: str
    command: str
    message: str
    actor: str
    exit_code: int
    occurred_at: str


class ErrorSummaryRow(NamedTuple):
    key: str
    events: int
    first_seen: str
    last_seen: str


class ErrorPruneResult(NamedTuple):
    deleted: int
    before: date
    remaining: int


def record_error(
    store: Store,
    *,
    code: str,
    command: str,
    message: str,
    actor: str = "",
    exit_code: int,
    occurred_at: str | None = None,
) -> ErrorEvent:
    """Persist one typed failure; called by the CLI error path."""
    if exit_code not in (1, 2):
        raise ValidationError(f"exit_code must be 1 or 2, got {exit_code}")
    fields = {
        "code": require_text("code", code, max_length=64),
        "command": require_text("command", command, max_length=120),
        "message": require_text("message", message[:_MAX_MESSAGE], max_length=_MAX_MESSAGE),
        "actor": optional_text("actor", actor, max_length=80),
        "exit_code": exit_code,
        "occurred_at": occurred_at or datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    with store.transaction():
        event_id = insert_fields(store, "error_events", fields)
    return get_error_event(store, event_id)


def get_error_event(store: Store, event_id: int) -> ErrorEvent:
    return get_record(store, ErrorEvent, "error_events", _COLUMNS, event_id, "error event")


def list_error_events(
    store: Store,
    *,
    code: str | None = None,
    command: str | None = None,
    actor: str | None = None,
    since: str | None = None,
    until: str | None = None,
    limit: int | None = None,
    offset: int = 0,
) -> list[ErrorEvent]:
    """Newest first, filtered by exact code/command/actor and day range."""
    first = parse_date("since", since).isoformat() if since else None
    last = parse_date("until", until).isoformat() if until else None
    if first is not None and last is not None and last < first:
        raise ValidationError(f"until {last} is before since {first}")
    return list_page(
        store,
        ErrorEvent,
        f"SELECT {_COLUMNS} FROM error_events"
        " WHERE (? IS NULL OR code = ?) AND (? IS NULL OR command = ?)"
        " AND (? IS NULL OR actor = ?)"
        " AND (? IS NULL OR substr(occurred_at, 1, 10) >= ?)"
        " AND (? IS NULL OR substr(occurred_at, 1, 10) <= ?)"
        " ORDER BY id DESC",
        (code, code, command, command, actor, actor, first, first, last, last),
        page=(limit, offset),
    )
