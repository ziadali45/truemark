"""Decisions on flagged outlier reviews: hold, release, confirm.

A flag says one replicate looks wild; it does not say why. The
workflow keeps the job blocked until a person decides:

- ``hold`` parks a flagged review while the reading is
  investigated (re-measure, check the fixture, ask the operator).
  Held and flagged both block completion.
- ``release`` accepts the reading as honest scatter. It needs a
  note and a second person: the reviewer who ran the test cannot
  release their own flag.
- ``confirm`` accepts that the suspect reading is an outlier to
  be excluded from the reported value, with the reason recorded.

Decisions are terminal. Re-running the review after a decision
creates fresh rows against the then-current replicates, so the
history of what was flagged, held and decided is never rewritten.
"""

from truemark.dates import parse_date
from truemark.errors import BlockedError, InvalidTransitionError, ValidationError
from truemark.outlier_review import OPEN_STATUSES, OutlierReview, get_review
from truemark.records import audit_change, update_fields
from truemark.store import Store
from truemark.validation import require_text


def _decide(
    store: Store,
    *,
    actor: str,
    review_id: int,
    decided_on: str,
    note: str,
    target: str,
    second_person: bool,
) -> OutlierReview:
    day = parse_date("decided_on", decided_on)
    reason = require_text("note", note, max_length=500)
    with store.mutation(actor) as actor:
        review = get_review(store, review_id)
        if review.status not in OPEN_STATUSES:
            raise InvalidTransitionError(
                f"outlier review {review.id} is {review.status}; "
                "only a flagged or held review can be decided"
            )
        if day < review.reviewed_on:
            raise ValidationError(f"decided_on {day} is before reviewed_on {review.reviewed_on}")
        if second_person and actor == review.reviewed_by:
            raise BlockedError(
                f"outlier review {review.id} was run by {review.reviewed_by}; "
                "releasing it needs a second person"
            )
        update_fields(
            store,
            "outlier_reviews",
            review_id,
            {
                "status": target,
                "decided_by": actor,
                "decided_on": day.isoformat(),
                "decision_note": reason,
            },
        )
        audit_change(
            store,
            actor,
            f"measurement.outlier_{target}",
            "job",
            review.job_id,
            f"review {review.id} point {review.point_id} {review.phase} {review.method}: {reason}",
        )
    return get_review(store, review_id)


def hold_review(
    store: Store, *, actor: str, review_id: int, decided_on: str, note: str = ""
) -> OutlierReview:
    """Park a flagged review for investigation; the job stays blocked.

    A hold is not a decision, so ``decided_on``/``decided_by`` are
    left unset — the schema check keeps that distinction honest —
    and the note records what is being investigated.
    """
    day = parse_date("decided_on", decided_on)
    with store.mutation(actor) as actor:
        review = get_review(store, review_id)
        if review.status != "flagged":
            raise InvalidTransitionError(
                f"outlier review {review.id} is {review.status}; only a flagged review can be held"
            )
        if day < review.reviewed_on:
            raise ValidationError(f"held_on {day} is before reviewed_on {review.reviewed_on}")
        update_fields(
            store,
            "outlier_reviews",
            review_id,
            {"status": "held", "decision_note": note.strip()},
        )
        audit_change(
            store,
            actor,
            "measurement.outlier_held",
            "job",
            review.job_id,
            f"review {review.id} point {review.point_id} {review.phase}"
            f" {review.method} held on {day}: {note.strip()}",
        )
    return get_review(store, review_id)


def release_review(
    store: Store, *, actor: str, review_id: int, decided_on: str, note: str
) -> OutlierReview:
    """Accept the suspect reading as honest scatter (second person)."""
    return _decide(
        store,
        actor=actor,
        review_id=review_id,
        decided_on=decided_on,
        note=note,
        target="released",
        second_person=True,
    )


def confirm_review(
    store: Store, *, actor: str, review_id: int, decided_on: str, note: str
) -> OutlierReview:
    """Confirm the suspect reading as an outlier to exclude."""
    return _decide(
        store,
        actor=actor,
        review_id=review_id,
        decided_on=decided_on,
        note=note,
        target="confirmed",
        second_person=False,
    )
