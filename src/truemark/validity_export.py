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

from datetime import date
from typing import NamedTuple

from truemark.certificates_reissue import resolve_current
from truemark.dates import parse_date
from truemark.errors import ValidationError
from truemark.store import Store
from truemark.validation import page_clause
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
