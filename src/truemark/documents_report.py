"""Document review-due reporting.

Periodic review keeps controlled documents current; this report
lists approved revisions whose next review falls inside the
horizon (or is already overdue), soonest first. Draft and
superseded revisions never appear: only the current approved
revision of an active document can fall due for review.
"""

from datetime import date
from typing import NamedTuple

from truemark.dates import parse_date
from truemark.errors import ValidationError
from truemark.store import Store


class ReviewDue(NamedTuple):
    document_code: str
    title: str
    revision: int
    effective_on: date | None
    next_review_on: date
    days_until_review: int
    overdue: bool


def review_due(store: Store, *, as_of: str, within_days: int = 90) -> list[ReviewDue]:
    day = parse_date("as_of", as_of)
    if isinstance(within_days, bool) or within_days < 0:
        raise ValidationError(f"within_days must not be negative, got {within_days}")
    rows = store.query_all(
        """
        SELECT d.code, d.title, r.revision, r.effective_on, r.next_review_on
        FROM document_revisions r JOIN controlled_documents d ON d.id = r.document_id
        WHERE r.status = 'approved' AND d.status = 'active'
          AND julianday(r.next_review_on) - julianday(?) <= ?
        ORDER BY r.next_review_on, d.code
        """,
        (day.isoformat(), within_days),
    )
    result: list[ReviewDue] = []
    for row in rows:
        next_review = date.fromisoformat(str(row["next_review_on"]))
        result.append(
            ReviewDue(
                document_code=str(row["code"]),
                title=str(row["title"]),
                revision=int(row["revision"]),
                effective_on=date.fromisoformat(str(row["effective_on"]))
                if row["effective_on"]
                else None,
                next_review_on=next_review,
                days_until_review=(next_review - day).days,
                overdue=next_review < day,
            )
        )
    return result
