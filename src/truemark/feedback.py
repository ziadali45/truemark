"""Customer feedback and complaints.

Feedback is a management-review input: scores trend by period,
complaints stay open until actioned, and low scores demand a
follow-up note before they can close.
"""

from datetime import date
from decimal import Decimal
from typing import NamedTuple

from truemark import records
from truemark.customers import get_customer
from truemark.dates import parse_date
from truemark.errors import BlockedError, ValidationError
from truemark.jobs import get_job
from truemark.store import Store
from truemark.validation import optional_text

CHANNELS = ("survey", "email", "phone", "complaint", "audit")
STATUSES = ("open", "actioned", "closed")


class Feedback(NamedTuple):
    id: int
    customer_id: int
    job_id: int | None
    received_on: date
    channel: str
    score: int | None
    comment: str
    follow_up: str
    status: str


_COLUMNS = "id, customer_id, job_id, received_on, channel, score, comment, follow_up, status"


def record_feedback(
    store: Store,
    *,
    actor: str,
    customer_id: int,
    received_on: str,
    channel: str,
    score: int | None = None,
    comment: str = "",
    job_id: int | None = None,
) -> Feedback:
    if channel not in CHANNELS:
        raise ValidationError(f"channel must be one of: {', '.join(CHANNELS)}")
    if score is not None and not 1 <= score <= 5:
        raise ValidationError("score must be between 1 and 5")
    received = parse_date("received_on", received_on)
    with store.mutation(actor) as actor:
        customer = get_customer(store, customer_id)
        if job_id is not None:
            get_job(store, job_id)
        feedback_id = records.insert_fields(
            store,
            "customer_feedback",
            {
                "customer_id": customer_id,
                "job_id": job_id,
                "received_on": received.isoformat(),
                "channel": channel,
                "score": score,
                "comment": optional_text("comment", comment, max_length=2000),
            },
        )
        records.audit_change(
            store, actor, "feedback.record", "customer", customer_id, f"{customer.code}:{channel}"
        )
    return get_feedback(store, feedback_id)


def get_feedback(store: Store, feedback_id: int) -> Feedback:
    return records.get_record(
        store, Feedback, "customer_feedback", _COLUMNS, feedback_id, "feedback"
    )


def list_feedback(
    store: Store,
    *,
    status: str | None = None,
    channel: str | None = None,
    limit: int | None = None,
    offset: int = 0,
) -> list[Feedback]:
    records.validate_status("feedback", status, STATUSES)
    if channel is not None and channel not in CHANNELS:
        raise ValidationError(f"channel must be one of: {', '.join(CHANNELS)}")
    return records.list_filtered(
        store,
        Feedback,
        "customer_feedback",
        _COLUMNS,
        [("status", status), ("channel", channel)],
        "received_on DESC, id DESC",
        (limit, offset),
    )


def set_feedback_status(
    store: Store, *, actor: str, feedback_id: int, status: str, follow_up: str = ""
) -> Feedback:
    records.validate_status("feedback", status, STATUSES)
    with store.mutation(actor) as actor:
        feedback = get_feedback(store, feedback_id)
        note = follow_up.strip() or feedback.follow_up
        low_score = feedback.score is not None and feedback.score <= 2
        if status == "closed" and low_score and not note:
            raise BlockedError("low-score feedback needs a follow-up note before closing")
        if status == "closed" and feedback.channel == "complaint" and not note:
            raise BlockedError("a complaint needs a follow-up note before closing")
        records.update_fields(
            store,
            "customer_feedback",
            feedback_id,
            {"status": status, "follow_up": note},
        )
        records.audit_change(
            store, actor, f"feedback.{status}", "customer", feedback.customer_id, str(feedback_id)
        )
    return get_feedback(store, feedback_id)


def feedback_summary(store: Store, *, since: str, until: str) -> dict[str, object]:
    start = parse_date("since", since)
    end = parse_date("until", until)
    rows = store.query_all(
        "SELECT channel, score, status FROM customer_feedback WHERE received_on BETWEEN ? AND ?",
        (start.isoformat(), end.isoformat()),
    )
    scores = [int(row["score"]) for row in rows if row["score"] is not None]
    average = (
        format(
            (Decimal(sum(scores)) / Decimal(len(scores))).quantize(Decimal("0.01")).normalize(), "f"
        )
        if scores
        else "0"
    )
    return {
        "total": len(rows),
        "scored": len(scores),
        "average_score": average,
        "low_scores": sum(1 for score in scores if score <= 2),
        "complaints": sum(1 for row in rows if row["channel"] == "complaint"),
        "open": sum(1 for row in rows if row["status"] == "open"),
    }
