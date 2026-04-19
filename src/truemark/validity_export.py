"""Bulk certificate validity export for the public lookup surface.

The single-number lookup answers one holder at a time; partners
who mirror the register — a customer portal, an accreditation
body's spot-check file, a recall mailing list — need the whole
validity picture in one pull, with exactly the public-safe
fields the lookup exposes and no more. This module is that
pull: every certificate with its verdict as of a stated date,
the current number a superseded certificate resolves to, and
how many days remain before the due date (negative once past).

The verdict wording is not reimplemented here. It comes from
``verification_public.verdict_for``, the same function the
single lookup uses, so an export row and a lookup answer for
the same number on the same date always agree. Rows are
ordered by due date, soonest first, because the consumers of
an export work the list from the top: past-due certificates
first, then the ones expiring soonest, with void and
superseded rows kept in place rather than hidden — a mirror
that silently drops a void certificate is worse than no
mirror at all.

Filtering is by verdict only. There is deliberately no
customer, instrument or issuer filter: those fields are not
public, and a filter on them would leak their existence
through row counts even if the values never printed.
"""

import csv
import io
from datetime import date, timedelta
from typing import NamedTuple

from truemark.certificates_reissue import resolve_current
from truemark.dates import parse_date
from truemark.errors import ValidationError
from truemark.store import Store
from truemark.validation import page_clause, require_positive_int
from truemark.verification_public import verdict_for

VERDICTS = ("in_force", "past_due", "superseded", "void")


class ValidityRow(NamedTuple):
    number: str
    verdict: str
    days_to_due: int
    result: str
    issued_on: date
    next_due_on: date
    status: str
    current_number: str


def _checked_verdict(verdict: str | None) -> str | None:
    if verdict is None:
        return None
    cleaned = verdict.strip().lower()
    if cleaned not in VERDICTS:
        raise ValidationError(f"verdict must be one of {', '.join(VERDICTS)}, got {verdict!r}")
    return cleaned


def _all_rows(store: Store, on: date) -> list[ValidityRow]:
    rows = store.query_all(
        "SELECT id, number, result, issued_on, next_due_on, status FROM certificates"
        " ORDER BY next_due_on, number"
    )
    exported: list[ValidityRow] = []
    for row in rows:
        due = date.fromisoformat(str(row["next_due_on"]))
        status = str(row["status"])
        current = resolve_current(store, int(row["id"]))
        exported.append(
            ValidityRow(
                number=str(row["number"]),
                result=str(row["result"]),
                issued_on=date.fromisoformat(str(row["issued_on"])),
                next_due_on=due,
                status=status,
                verdict=verdict_for(status, due, on),
                days_to_due=(due - on).days,
                current_number=current.number if current is not None else "",
            )
        )
    return exported


def export_rows(
    store: Store,
    *,
    as_of: str,
    verdict: str | None = None,
    limit: int | None = None,
    offset: int = 0,
) -> list[ValidityRow]:
    """Validity rows as of a date, soonest due first, optionally one verdict."""
    on = parse_date("as_of", as_of)
    wanted = _checked_verdict(verdict)
    page_clause(limit, offset)  # validates the page window; slicing is in memory
    rows = [row for row in _all_rows(store, on) if wanted is None or row.verdict == wanted]
    return rows[offset:] if limit is None else rows[offset : offset + limit]


class ValiditySummary(NamedTuple):
    as_of: date
    total: int
    in_force: int
    past_due: int
    superseded: int
    void: int
    expiring_30_days: int
    expiring_90_days: int
    longest_past_due_days: int


class DueBucket(NamedTuple):
    bucket: str
    certificates: int
    earliest_due_on: date | None


class ValidityCsv(NamedTuple):
    as_of: date
    verdict: str
    row_count: int
    csv_text: str


def expiring_soon(store: Store, *, as_of: str, within_days: int = 90) -> list[ValidityRow]:
    """Current certificates due inside the window, soonest first.

    Past-due certificates are excluded: they are already late
    and belong on the recall list, not the reminder list. The
    window is inclusive at both ends, so a certificate due
    exactly ``within_days`` after ``as_of`` is included.
    """
    on = parse_date("as_of", as_of)
    window = require_positive_int("within_days", within_days, maximum=3650)
    horizon = on + timedelta(days=window)
    return [
        row
        for row in _all_rows(store, on)
        if row.status == "current" and on <= row.next_due_on <= horizon
    ]


def validity_summary(store: Store, *, as_of: str) -> ValiditySummary:
    """Verdict totals plus the two reminder horizons partners ask for."""
    on = parse_date("as_of", as_of)
    rows = _all_rows(store, on)
    counts = {verdict: 0 for verdict in VERDICTS}
    for row in rows:
        counts[row.verdict] += 1
    current_due = [row.days_to_due for row in rows if row.status == "current"]
    return ValiditySummary(
        as_of=on,
        total=len(rows),
        in_force=counts["in_force"],
        past_due=counts["past_due"],
        superseded=counts["superseded"],
        void=counts["void"],
        expiring_30_days=sum(1 for days in current_due if 0 <= days <= 30),
        expiring_90_days=sum(1 for days in current_due if 0 <= days <= 90),
        longest_past_due_days=max((-days for days in current_due if days < 0), default=0),
    )


_BUCKET_EDGES = (
    ("past_due", None, -1),
    ("due_0_30", 0, 30),
    ("due_31_90", 31, 90),
    ("due_91_180", 91, 180),
    ("due_over_180", 181, None),
)


def due_buckets(store: Store, *, as_of: str) -> list[DueBucket]:
    """Current certificates by days-to-due band, for workload planning.

    Every band is reported even when empty, so a planning
    spreadsheet never has to guess whether a missing row means
    zero or means the export was truncated.
    """
    on = parse_date("as_of", as_of)
    current = [row for row in _all_rows(store, on) if row.status == "current"]
    buckets: list[DueBucket] = []
    for name, low, high in _BUCKET_EDGES:
        members = [
            row
            for row in current
            if (low is None or row.days_to_due >= low) and (high is None or row.days_to_due <= high)
        ]
        buckets.append(
            DueBucket(
                bucket=name,
                certificates=len(members),
                earliest_due_on=min((row.next_due_on for row in members), default=None),
            )
        )
    return buckets


def export_csv(store: Store, *, as_of: str, verdict: str | None = None) -> ValidityCsv:
    """The export as CSV text a partner system can ingest verbatim.

    Column order matches the row fields a reader scans first:
    number and verdict lead, dates follow, and the current
    number a superseded row resolves to closes the line.
    """
    on = parse_date("as_of", as_of)
    wanted = _checked_verdict(verdict)
    rows = [row for row in _all_rows(store, on) if wanted is None or row.verdict == wanted]
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(
        [
            "number",
            "verdict",
            "days_to_due",
            "result",
            "issued_on",
            "next_due_on",
            "status",
            "current_number",
        ]
    )
    for row in rows:
        writer.writerow(
            [
                row.number,
                row.verdict,
                row.days_to_due,
                row.result,
                row.issued_on.isoformat(),
                row.next_due_on.isoformat(),
                row.status,
                row.current_number,
            ]
        )
    return ValidityCsv(
        as_of=on, verdict=wanted or "all", row_count=len(rows), csv_text=buffer.getvalue()
    )
