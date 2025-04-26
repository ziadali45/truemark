"""Deciding interval reviews and summarising their history."""

from typing import NamedTuple

from truemark import records
from truemark.dates import add_months, parse_date
from truemark.errors import ConflictError
from truemark.instruments import get_instrument
from truemark.interval_history import IntervalReview, get_review, list_reviews
from truemark.store import Store
from truemark.validation import optional_text, require_choice


def decide_review(
    store: Store,
    *,
    actor: str,
    review_id: int,
    decision: str,
    decided_on: str,
    note: str | None = None,
) -> IntervalReview:
    """Apply or reject a pending review; applying moves the interval."""
    require_choice("decision", decision, ("applied", "rejected"))
    day = parse_date("decided_on", decided_on)
    with store.mutation(actor) as actor:
        review = get_review(store, review_id)
        records.require_status("interval review", review.code, review.decision, "pending")
        if day < review.reviewed_on:
            raise ConflictError(f"decided_on {day} is before reviewed_on {review.reviewed_on}")
        if decision == "applied":
            instrument = get_instrument(store, review.instrument_id)
            if instrument.interval_months != review.current_months:
                raise ConflictError(
                    f"instrument {instrument.code} interval is now "
                    f"{instrument.interval_months} months, review assumed "
                    f"{review.current_months}; record a fresh review"
                )
            next_due = (
                add_months(instrument.last_calibrated_on, review.recommended_months)
                if instrument.last_calibrated_on is not None
                else None
            )
            records.update_fields(
                store,
                "instruments",
                instrument.id,
                {
                    "interval_months": review.recommended_months,
                    "next_due_on": next_due.isoformat() if next_due else None,
                },
            )
        records.update_fields(
            store,
            "interval_reviews",
            review_id,
            {
                "decision": decision,
                "decided_by": actor,
                "decided_on": day.isoformat(),
                "decision_note": optional_text("note", note),
            },
        )
        records.audit_change(
            store, actor, f"interval_review.{decision}", "interval_review", review_id, review.code
        )
    return get_review(store, review_id)


class IntervalHistorySummary(NamedTuple):
    instrument_id: int
    reviews: int
    applied: int
    rejected: int
    pending: int
    extensions: int
    shortenings: int
    net_months_change: int


def history_summary(store: Store, instrument_id: int) -> IntervalHistorySummary:
    instrument = get_instrument(store, instrument_id)
    reviews = list_reviews(store, instrument_id=instrument.id)
    applied = [review for review in reviews if review.decision == "applied"]
    return IntervalHistorySummary(
        instrument_id=instrument.id,
        reviews=len(reviews),
        applied=len(applied),
        rejected=sum(1 for review in reviews if review.decision == "rejected"),
        pending=sum(1 for review in reviews if review.decision == "pending"),
        extensions=sum(1 for review in applied if review.action == "extend"),
        shortenings=sum(1 for review in applied if review.action == "shorten"),
        net_months_change=sum(
            review.recommended_months - review.current_months for review in applied
        ),
    )
