"""Findings a reviewer raises against one submission.

A finding is the reviewer's written objection, categorised so the
laboratory can later see whether second-person checks mostly catch
missing readings, weak uncertainty statements or paperwork. Major
findings block approval until the submitter resolves them (the
reviewer who raised one cannot quietly clear it); minor findings
are recorded advice and never hold the job up.
"""

from datetime import date
from typing import NamedTuple

from truemark.data_reviews import get_review
from truemark.dates import parse_date
from truemark.errors import ConflictError, InvalidTransitionError
from truemark.records import audit_change, get_record, insert_fields, list_records, update_fields
from truemark.store import Store
from truemark.validation import require_choice, require_text

CATEGORIES = ("points", "uncertainty", "standard", "documentation", "other")
SEVERITIES = ("minor", "major")
_COLUMNS = (
    "id, review_id, category, severity, detail, raised_by, raised_on, "
    "resolved_by, resolved_on, resolution"
)


class ReviewFinding(NamedTuple):
    id: int
    review_id: int
    category: str
    severity: str
    detail: str
    raised_by: str
    raised_on: date
    resolved_by: str
    resolved_on: date | None
    resolution: str

    @property
    def open(self) -> bool:
        return self.resolved_on is None


def add_finding(
    store: Store, *, actor: str, review_id: int, category: str, severity: str, detail: str, on: str
) -> ReviewFinding:
    """Raise a finding; only the assigned reviewer, only while pending."""
    category = require_choice("category", category, CATEGORIES)
    severity = require_choice("severity", severity, SEVERITIES)
    detail = require_text("detail", detail, max_length=500)
    raised_on = parse_date("on", on)
    with store.mutation(actor) as actor:
        review = get_review(store, review_id)
        if review.status != "pending":
            raise InvalidTransitionError(f"review {review_id} is {review.status}; findings frozen")
        if actor != review.reviewer:
            raise ConflictError(f"review {review_id} belongs to {review.reviewer}, not {actor}")
        if raised_on < review.submitted_on:
            raise ConflictError(f"finding {raised_on} precedes submission {review.submitted_on}")
        finding_id = insert_fields(
            store,
            "data_review_findings",
            {
                "review_id": review_id,
                "category": category,
                "severity": severity,
                "detail": detail,
                "raised_by": actor,
                "raised_on": raised_on.isoformat(),
            },
        )
        audit_change(
            store,
            actor,
            "data_review.finding",
            "job",
            review.job_id,
            f"review {review_id} {severity} {category}: {detail}",
        )
    return get_finding(store, finding_id)


def get_finding(store: Store, finding_id: int) -> ReviewFinding:
    return get_record(
        store, ReviewFinding, "data_review_findings", _COLUMNS, finding_id, "review finding"
    )


def list_findings(store: Store, review_id: int) -> list[ReviewFinding]:
    """Findings oldest first, majors ahead of minors on the same day."""
    get_review(store, review_id)
    return list_records(
        store,
        ReviewFinding,
        f"SELECT {_COLUMNS} FROM data_review_findings WHERE review_id = ?"
        " ORDER BY raised_on, severity DESC, id",
        (review_id,),
    )


def resolve_finding(
    store: Store, *, actor: str, finding_id: int, resolution: str, on: str
) -> ReviewFinding:
    """Clear a finding with what was done; never by its raiser.

    Resolution is only possible while the review is still pending:
    once decided, the finding list is the historical record of why.
    """
    resolution = require_text("resolution", resolution, max_length=500)
    resolved_on = parse_date("on", on)
    with store.mutation(actor) as actor:
        finding = get_finding(store, finding_id)
        if not finding.open:
            raise ConflictError(f"finding {finding_id} was already resolved")
        if actor == finding.raised_by:
            raise ConflictError("the reviewer who raised a finding cannot resolve it")
        review = get_review(store, finding.review_id)
        if review.status != "pending":
            raise InvalidTransitionError(
                f"review {review.id} is {review.status}; its findings are frozen"
            )
        if resolved_on < finding.raised_on:
            raise ConflictError(f"resolved_on {resolved_on} precedes raised_on {finding.raised_on}")
        update_fields(
            store,
            "data_review_findings",
            finding_id,
            {
                "resolved_by": actor,
                "resolved_on": resolved_on.isoformat(),
                "resolution": resolution,
            },
        )
        audit_change(store, actor, "data_review.finding_resolved", "job", review.job_id, resolution)
    return get_finding(store, finding_id)
