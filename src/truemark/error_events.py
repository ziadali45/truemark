"""Structured error tracking: CLI failures, kept in the database.

Every failure the CLI reports is recorded here with its stable
code, the command that raised it, the actor named on the command
line (possibly blank or unregistered — that is often the error
itself, so recording never goes through the actor registry) and
the exit code returned. That covers typed ``TruemarkError``
refusals and, under code ``unhandled_error``, unexpected
exceptions that escaped a handler (see :func:`record_unhandled`).
The log is local operational evidence: which failures operators
actually hit, and how often. Retention is explicit through
:func:`prune_error_events`; nothing expires silently.
"""

from datetime import date, datetime, timezone
from typing import NamedTuple

from truemark.dates import parse_date
from truemark.errors import InternalError, TruemarkError, ValidationError
from truemark.records import audit_change, count_where, get_record, insert_fields, list_page
from truemark.store import Store
from truemark.validation import optional_text, require_choice, require_text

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


def unhandled_message(error: BaseException) -> str:
    """One-line ``Type: detail`` summary of an unexpected exception."""
    detail = str(error).strip() or "(no message)"
    return f"{type(error).__name__}: {detail}"


def record_unhandled(store: Store, *, command: str, actor: str, error: BaseException) -> ErrorEvent:
    """Persist an unexpected exception under ``unhandled_error``.

    Typed errors are refused here: they already carry a stable
    code and go through :func:`record_error`, and recording one
    as unhandled would erase that distinction from the log.
    """
    if isinstance(error, TruemarkError):
        raise ValidationError("typed errors are recorded with their own code")
    if isinstance(error, (KeyboardInterrupt, SystemExit)):
        raise ValidationError("operator interrupts are not error events")
    return record_error(
        store,
        code=InternalError.code,
        command=command,
        message=unhandled_message(error),
        actor=actor,
        exit_code=InternalError.exit_code,
    )


def get_error_event(store: Store, event_id: int) -> ErrorEvent:
    return get_record(store, ErrorEvent, "error_events", _COLUMNS, event_id, "error event")


def list_error_events(
    store: Store,
    *,
    code: str | None = None,
    command: str | None = None,
    actor: str | None = None,
    exit_code: int | None = None,
    since: str | None = None,
    until: str | None = None,
    limit: int | None = None,
    offset: int = 0,
) -> list[ErrorEvent]:
    """Newest first, filtered by exact code/command/actor/exit and day range."""
    if exit_code is not None and exit_code not in (1, 2):
        raise ValidationError(f"exit_code must be 1 or 2, got {exit_code}")
    first = parse_date("since", since).isoformat() if since else None
    last = parse_date("until", until).isoformat() if until else None
    if first is not None and last is not None and last < first:
        raise ValidationError(f"until {last} is before since {first}")
    return list_page(
        store,
        ErrorEvent,
        f"SELECT {_COLUMNS} FROM error_events"
        " WHERE (? IS NULL OR code = ?) AND (? IS NULL OR command = ?)"
        " AND (? IS NULL OR actor = ?) AND (? IS NULL OR exit_code = ?)"
        " AND (? IS NULL OR substr(occurred_at, 1, 10) >= ?)"
        " AND (? IS NULL OR substr(occurred_at, 1, 10) <= ?)"
        " ORDER BY id DESC",
        (
            code,
            code,
            command,
            command,
            actor,
            actor,
            exit_code,
            exit_code,
            first,
            first,
            last,
            last,
        ),
        page=(limit, offset),
    )


# One literal query per summary dimension: the grouping column is
# never interpolated, so a new dimension is a new reviewed query.
_SUMMARY_QUERIES = {
    "code": (
        "SELECT code AS key, COUNT(*) AS events, MIN(occurred_at) AS first_seen,"
        " MAX(occurred_at) AS last_seen FROM error_events"
        " WHERE (? IS NULL OR substr(occurred_at, 1, 10) >= ?)"
        " GROUP BY code ORDER BY events DESC, code"
    ),
    "command": (
        "SELECT command AS key, COUNT(*) AS events, MIN(occurred_at) AS first_seen,"
        " MAX(occurred_at) AS last_seen FROM error_events"
        " WHERE (? IS NULL OR substr(occurred_at, 1, 10) >= ?)"
        " GROUP BY command ORDER BY events DESC, command"
    ),
    "actor": (
        "SELECT actor AS key, COUNT(*) AS events, MIN(occurred_at) AS first_seen,"
        " MAX(occurred_at) AS last_seen FROM error_events"
        " WHERE (? IS NULL OR substr(occurred_at, 1, 10) >= ?)"
        " GROUP BY actor ORDER BY events DESC, actor"
    ),
    "exit_code": (
        "SELECT CAST(exit_code AS TEXT) AS key, COUNT(*) AS events,"
        " MIN(occurred_at) AS first_seen, MAX(occurred_at) AS last_seen"
        " FROM error_events"
        " WHERE (? IS NULL OR substr(occurred_at, 1, 10) >= ?)"
        " GROUP BY exit_code ORDER BY events DESC, exit_code"
    ),
    "day": (
        "SELECT substr(occurred_at, 1, 10) AS key, COUNT(*) AS events,"
        " MIN(occurred_at) AS first_seen, MAX(occurred_at) AS last_seen"
        " FROM error_events"
        " WHERE (? IS NULL OR substr(occurred_at, 1, 10) >= ?)"
        " GROUP BY substr(occurred_at, 1, 10) ORDER BY key DESC"
    ),
}

SUMMARY_DIMENSIONS = ("code", "command", "actor", "exit_code", "day")


def error_summary(
    store: Store, *, by: str = "code", since: str | None = None
) -> list[ErrorSummaryRow]:
    """Failure counts grouped by one dimension, busiest first.

    ``day`` is the exception: newest day first, so a reviewer sees
    whether failures are rising without reading counts as a trend.
    """
    dimension = require_choice("by", by, SUMMARY_DIMENSIONS)
    first = parse_date("since", since).isoformat() if since else None
    rows = store.query_all(_SUMMARY_QUERIES[dimension], (first, first))
    return [
        ErrorSummaryRow(
            key=str(row["key"]) or "(none)",
            events=int(row["events"]),
            first_seen=str(row["first_seen"]),
            last_seen=str(row["last_seen"]),
        )
        for row in rows
    ]


def prune_error_events(store: Store, *, actor: str, before: str) -> ErrorPruneResult:
    """Delete events older than a day; the prune itself is audited.

    Retention is a deliberate act by a named actor, never a side
    effect of recording, so the log cannot quietly eat its own
    evidence of a recurring failure.
    """
    cutoff = parse_date("before", before)
    with store.mutation(actor) as actor:
        cursor = store.execute(
            "DELETE FROM error_events WHERE substr(occurred_at, 1, 10) < ?",
            (cutoff.isoformat(),),
        )
        deleted = cursor.rowcount if cursor.rowcount > 0 else 0
        remaining = count_where(store, "SELECT COUNT(*) FROM error_events", ())
        audit_change(
            store,
            actor,
            "error_event.prune",
            "error_event",
            0,
            f"before {cutoff.isoformat()}: deleted {deleted}, remaining {remaining}",
        )
    return ErrorPruneResult(deleted=deleted, before=cutoff, remaining=remaining)
