"""Public certificate lookup by number.

The code check answers "is this printed code genuine?"; a holder
who has lost the code still needs "does this certificate number
exist, and is it still in force?" This lookup answers that with
public-safe fields only: number, result, issue and due dates,
status and the successor number when superseded. It never exposes
the customer, the instrument serial or who issued it, so it can
sit behind an unauthenticated page. A void certificate reports as
void rather than vanishing, because a presented void certificate
is exactly what a checker must be told about.

It also surfaces the forgery signal the check log already holds:
a burst of unknown-code presentations in the recent window means
fabricated certificates may be circulating, and the lookup says so
instead of leaving the pattern buried in a summary count.
"""

import sqlite3
from datetime import date, timedelta
from typing import NamedTuple

from truemark.certificates_reissue import resolve_current
from truemark.dates import parse_date
from truemark.errors import NotFoundError, ValidationError
from truemark.store import Store
from truemark.validation import require_text


class PublicLookup(NamedTuple):
    number: str
    result: str
    issued_on: date
    next_due_on: date
    status: str
    verdict: str
    days_to_due: int
    current_number: str
    verification_code_status: str
    checks_in_window: int
    unknown_checks_in_window: int
    forgery_signal: bool


def verdict_for(status: str, next_due_on: date, on: date) -> str:
    """The plain-language validity verdict for one certificate.

    Shared by the single-number public lookup and the bulk
    validity export so the two public surfaces can never drift:
    void and superseded report as themselves however their dates
    look, a current certificate past its due date is past due,
    and everything else current is in force.
    """
    if status == "void":
        return "void"
    if status == "superseded":
        return "superseded"
    if next_due_on < on:
        return "past_due"
    return "in_force"


def _certificate_row(store: Store, number: str) -> sqlite3.Row | None:
    return store.query_one(
        "SELECT id, number, issued_on, result, next_due_on, status"
        " FROM certificates WHERE number = ?",
        (number,),
    )


def public_lookup(
    store: Store, *, number: str, as_of: str, window_days: int = 30, unknown_threshold: int = 5
) -> PublicLookup:
    """Public-safe status for one certificate number.

    ``verdict`` is the plain-language answer: ``in_force``,
    ``past_due`` (current but its next due date has passed),
    ``superseded`` or ``void``. The forgery signal trips when
    unknown-code checks in the window reach ``unknown_threshold``.
    """
    cleaned = require_text("number", number, max_length=64)
    on = parse_date("as_of", as_of)
    if isinstance(window_days, bool) or not isinstance(window_days, int) or window_days < 1:
        raise ValidationError(f"window_days must be a positive integer, got {window_days!r}")
    if (
        isinstance(unknown_threshold, bool)
        or not isinstance(unknown_threshold, int)
        or unknown_threshold < 1
    ):
        raise ValidationError(
            f"unknown_threshold must be a positive integer, got {unknown_threshold!r}"
        )
    row = _certificate_row(store, cleaned)
    if row is None:
        raise NotFoundError(f"certificate {cleaned!r} not found")
    issued_on = date.fromisoformat(str(row["issued_on"]))
    next_due_on = date.fromisoformat(str(row["next_due_on"]))
    status = str(row["status"])
    verdict = verdict_for(status, next_due_on, on)
    current = resolve_current(store, int(row["id"]))
    code_row = store.query_one(
        "SELECT status FROM verification_codes WHERE certificate_id = ?"
        " ORDER BY issued_on DESC, id DESC LIMIT 1",
        (int(row["id"]),),
    )
    since = (on - timedelta(days=window_days - 1)).isoformat()
    counts = store.query_one(
        "SELECT COUNT(*) AS total,"
        " COALESCE(SUM(CASE WHEN outcome = 'unknown' THEN 1 ELSE 0 END), 0) AS unknown"
        " FROM verification_checks WHERE checked_on BETWEEN ? AND ?",
        (since, on.isoformat()),
    )
    total = int(counts["total"]) if counts is not None else 0
    unknown = int(counts["unknown"]) if counts is not None else 0
    return PublicLookup(
        number=str(row["number"]),
        result=str(row["result"]),
        issued_on=issued_on,
        next_due_on=next_due_on,
        status=status,
        verdict=verdict,
        days_to_due=(next_due_on - on).days,
        current_number=current.number if current is not None else "",
        verification_code_status=str(code_row["status"]) if code_row is not None else "none",
        checks_in_window=total,
        unknown_checks_in_window=unknown,
        forgery_signal=unknown >= unknown_threshold,
    )


def lookup_verdict_counts(store: Store, *, as_of: str) -> dict[str, int]:
    """How many current certificates are in force versus past due.

    The register-level companion to the single lookup: a rising
    past-due count is recall work waiting to be scheduled.
    """
    on = parse_date("as_of", as_of)
    rows = store.query_all(
        "SELECT status, next_due_on FROM certificates ORDER BY status, next_due_on"
    )
    counts = {"in_force": 0, "past_due": 0, "superseded": 0, "void": 0}
    for row in rows:
        verdict = verdict_for(str(row["status"]), date.fromisoformat(str(row["next_due_on"])), on)
        counts[verdict] += 1
    return counts
