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


class OverdueApproval(NamedTuple):
    document_code: str
    revision: int
    chain_id: int
    step_id: int
    position: int
    role: str
    assignee: str
    due_on: date
    days_overdue: int


def overdue_approvals(store: Store, *, as_of: str) -> list[OverdueApproval]:
    """Current pending chain steps past due, longest-waiting first.

    Only the step actually blocking its chain appears: a later step
    past its nominal due date is not yet anyone's fault while an
    earlier reviewer still holds the revision.
    """
    day = parse_date("as_of", as_of)
    rows = store.query_all(
        "SELECT d.code, r.revision, c.id AS chain_id, s.id AS step_id, s.position,"
        " s.role, s.assignee, s.due_on FROM document_approval_steps s"
        " JOIN document_approval_chains c ON c.id = s.chain_id AND c.status = 'open'"
        " JOIN document_revisions r ON r.id = c.revision_id"
        " JOIN controlled_documents d ON d.id = r.document_id"
        " WHERE s.status = 'pending' AND s.due_on < ?"
        " AND NOT EXISTS (SELECT 1 FROM document_approval_steps e"
        " WHERE e.chain_id = s.chain_id AND e.position < s.position"
        " AND e.status != 'approved')"
        " ORDER BY s.due_on, d.code, s.position",
        (day.isoformat(),),
    )
    result: list[OverdueApproval] = []
    for row in rows:
        due = date.fromisoformat(str(row["due_on"]))
        result.append(
            OverdueApproval(
                document_code=str(row["code"]),
                revision=int(row["revision"]),
                chain_id=int(row["chain_id"]),
                step_id=int(row["step_id"]),
                position=int(row["position"]),
                role=str(row["role"]),
                assignee=str(row["assignee"]),
                due_on=due,
                days_overdue=(day - due).days,
            )
        )
    return result
