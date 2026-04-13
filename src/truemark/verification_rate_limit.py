"""Rate limiting for the public certificate lookup.

The public lookup answers anyone who knows a certificate
number, which makes it an enumeration oracle: walk the number
space and harvest which certificates exist. The guarded lookup
counts each source's attempts inside a rolling window and
refuses past the limit, recording every attempt — found, not
found and blocked — so probing is visible in the log rather
than silent. A reset clears a source's window without deleting
its history: counting starts after the latest reset, and the
attempts before it stay on record for whoever reviews them.
"""

from datetime import datetime, timedelta
from typing import NamedTuple

from truemark import records
from truemark.errors import NotFoundError, RateLimitError, ValidationError
from truemark.store import Store
from truemark.validation import require_text
from truemark.verification_public import PublicLookup, public_lookup

DEFAULT_LIMIT = 20
DEFAULT_WINDOW_MINUTES = 60


def _parse_moment(field: str, value: str) -> datetime:
    try:
        moment = datetime.fromisoformat(value)
    except ValueError:
        raise ValidationError(f"{field} must be an ISO datetime, got {value!r}") from None
    if moment.tzinfo is not None:
        raise ValidationError(f"{field} must be a naive local datetime, got {value!r}")
    return moment


def _validate_window(limit: int, window_minutes: int) -> None:
    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
        raise ValidationError(f"limit must be a positive integer, got {limit!r}")
    if isinstance(window_minutes, bool) or not isinstance(window_minutes, int):
        raise ValidationError(f"window_minutes must be an integer, got {window_minutes!r}")
    if not 1 <= window_minutes <= 1440:
        raise ValidationError(f"window_minutes must be 1-1440, got {window_minutes}")


def _window_start(store: Store, source: str, moment: datetime, window_minutes: int) -> str:
    start = moment - timedelta(minutes=window_minutes)
    reset = store.query_one(
        "SELECT MAX(reset_at) AS latest FROM public_lookup_resets WHERE source_key = ?",
        (source,),
    )
    if reset is not None and reset["latest"] is not None:
        start = max(start, datetime.fromisoformat(str(reset["latest"])))
    return start.isoformat(timespec="seconds")


def _attempts_in_window(
    store: Store, source: str, moment: datetime, window_minutes: int
) -> tuple[int, int, str]:
    """(counted attempts, unknown attempts, oldest counted moment)."""
    row = store.query_one(
        "SELECT COUNT(*) AS total,"
        " COALESCE(SUM(CASE WHEN outcome = 'not_found' THEN 1 ELSE 0 END), 0) AS unknown,"
        " MIN(attempted_at) AS oldest FROM public_lookup_attempts"
        " WHERE source_key = ? AND outcome <> 'blocked'"
        " AND attempted_at > ? AND attempted_at <= ?",
        (
            source,
            _window_start(store, source, moment, window_minutes),
            moment.isoformat(timespec="seconds"),
        ),
    )
    if row is None:
        raise ValidationError("lookup attempt count query returned no row")
    return int(row["total"]), int(row["unknown"]), str(row["oldest"] or "")


def _record(store: Store, source: str, number: str, outcome: str, moment: datetime) -> None:
    store.execute(
        "INSERT INTO public_lookup_attempts (source_key, number, outcome, attempted_at)"
        " VALUES (?, ?, ?, ?)",
        (source, number, outcome, moment.isoformat(timespec="seconds")),
    )


def guarded_public_lookup(
    store: Store,
    *,
    source: str,
    number: str,
    now: str,
    limit: int = DEFAULT_LIMIT,
    window_minutes: int = DEFAULT_WINDOW_MINUTES,
) -> PublicLookup:
    """Public lookup under a per-source rolling-window limit.

    The limit counts answered attempts (found and not found);
    blocked attempts are recorded but do not extend the window,
    so a probing source cannot keep itself blocked forever and
    a legitimate one recovers when its oldest attempt ages out.
    The refusal names when that recovery happens.
    """
    cleaned_source = require_text("source", source, max_length=128)
    cleaned_number = require_text("number", number, max_length=64)
    moment = _parse_moment("now", now)
    _validate_window(limit, window_minutes)
    counted, _unknown, oldest = _attempts_in_window(store, cleaned_source, moment, window_minutes)
    if counted >= limit:
        _record(store, cleaned_source, cleaned_number, "blocked", moment)
        retry = datetime.fromisoformat(oldest) + timedelta(minutes=window_minutes)
        raise RateLimitError(
            f"source {cleaned_source} made {counted} lookups in "
            f"{window_minutes} minutes; retry after {retry.isoformat(timespec='seconds')}"
        )
    try:
        found = public_lookup(store, number=cleaned_number, as_of=moment.date().isoformat())
    except NotFoundError:
        _record(store, cleaned_source, cleaned_number, "not_found", moment)
        raise
    _record(store, cleaned_source, cleaned_number, "found", moment)
    return found


class SourceStats(NamedTuple):
    source_key: str
    attempts_in_window: int
    unknown_in_window: int
    blocked_in_window: int
    limit: int
    blocked: bool


def lookup_source_stats(
    store: Store,
    *,
    now: str,
    limit: int = DEFAULT_LIMIT,
    window_minutes: int = DEFAULT_WINDOW_MINUTES,
) -> list[SourceStats]:
    """Every source seen in the window, busiest first.

    One aggregate query: attempts count only after the later of
    the window start and the source's latest reset, matching
    the guarded lookup's counting exactly.
    """
    moment = _parse_moment("now", now)
    _validate_window(limit, window_minutes)
    since = (moment - timedelta(minutes=window_minutes)).isoformat(timespec="seconds")
    until = moment.isoformat(timespec="seconds")
    rows = store.query_all(
        "SELECT a.source_key AS source_key,"
        " SUM(CASE WHEN a.outcome <> 'blocked' THEN 1 ELSE 0 END) AS counted,"
        " SUM(CASE WHEN a.outcome = 'not_found' THEN 1 ELSE 0 END) AS unknown,"
        " SUM(CASE WHEN a.outcome = 'blocked' THEN 1 ELSE 0 END) AS blocked"
        " FROM public_lookup_attempts a"
        " WHERE a.attempted_at > ? AND a.attempted_at <= ?"
        " AND a.attempted_at > COALESCE("
        "  (SELECT MAX(r.reset_at) FROM public_lookup_resets r"
        "   WHERE r.source_key = a.source_key), '')"
        " GROUP BY a.source_key ORDER BY counted DESC, a.source_key",
        (since, until),
    )
    return [
        SourceStats(
            str(row["source_key"]),
            int(row["counted"]),
            int(row["unknown"]),
            int(row["blocked"]),
            limit,
            int(row["counted"]) >= limit,
        )
        for row in rows
    ]


class LookupReset(NamedTuple):
    id: int
    source_key: str
    reset_at: str
    reset_by: str
    reason: str


def reset_lookup_source(
    store: Store, *, actor: str, source: str, now: str, reason: str
) -> LookupReset:
    """Clear one source's window, keeping its attempt history."""
    cleaned_source = require_text("source", source, max_length=128)
    cleaned_reason = require_text("reason", reason)
    moment = _parse_moment("now", now)
    with store.mutation(actor) as actor:
        reset_id = records.insert_fields(
            store,
            "public_lookup_resets",
            {
                "source_key": cleaned_source,
                "reset_at": moment.isoformat(timespec="seconds"),
                "reset_by": actor,
                "reason": cleaned_reason,
            },
        )
        records.audit_change(
            store,
            actor,
            "certificate.lookup_reset",
            "lookup_source",
            reset_id,
            f"{cleaned_source}: {cleaned_reason}",
        )
    return records.get_record(
        store,
        LookupReset,
        "public_lookup_resets",
        "id, source_key, reset_at, reset_by, reason",
        reset_id,
        "lookup reset",
    )


class LookupAttempt(NamedTuple):
    id: int
    source_key: str
    number: str
    outcome: str
    attempted_at: str


def list_lookup_attempts(
    store: Store,
    *,
    source: str | None = None,
    outcome: str | None = None,
    limit: int | None = None,
    offset: int = 0,
) -> list[LookupAttempt]:
    """Attempt history, newest first, optionally per source or outcome.

    Blocked attempts stay in the list: the probing pattern is the
    evidence a reviewer needs, and hiding refusals would make a
    blocked source look quiet.
    """
    records.validate_status("lookup outcome", outcome, ("found", "not_found", "blocked"))
    cleaned_source = require_text("source", source, max_length=128) if source else None
    return records.list_filtered(
        store,
        LookupAttempt,
        "public_lookup_attempts",
        "id, source_key, number, outcome, attempted_at",
        [("source_key", cleaned_source), ("outcome", outcome)],
        "attempted_at DESC, id DESC",
        page=(limit, offset),
    )


def list_lookup_resets(
    store: Store, *, source: str | None = None, limit: int | None = None, offset: int = 0
) -> list[LookupReset]:
    """Reset history, newest first; resets never delete attempts."""
    cleaned_source = require_text("source", source, max_length=128) if source else None
    return records.list_filtered(
        store,
        LookupReset,
        "public_lookup_resets",
        "id, source_key, reset_at, reset_by, reason",
        [("source_key", cleaned_source)],
        "reset_at DESC, id DESC",
        page=(limit, offset),
    )
