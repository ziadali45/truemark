"""Calibration interval optimisation history.

Advice alone does not change an interval: a review freezes the
recommendation and its evidence (worst as-found ratio, jobs
considered) on a date, and a named decision applies or rejects
it. Applying updates the instrument interval and recomputes its
next due date from the last calibration in the same transaction,
so the history always explains why the interval is what it is.
"""

from datetime import date
from decimal import Decimal
from typing import NamedTuple

from truemark import records
from truemark.dates import parse_date
from truemark.errors import ConflictError
from truemark.instruments import get_instrument
from truemark.intervals import interval_advice
from truemark.specs import InstrumentStatus
from truemark.store import Store
from truemark.validation import require_code

DECISIONS = ("pending", "applied", "rejected")


class IntervalReview(NamedTuple):
    id: int
    code: str
    instrument_id: int
    reviewed_on: date
    reviewed_by: str
    current_months: int
    recommended_months: int
    action: str
    worst_ratio: Decimal
    jobs_considered: int
    rationale: str
    decision: str
    decided_by: str
    decided_on: date | None
    decision_note: str


_COLUMNS = (
    "id, code, instrument_id, reviewed_on, reviewed_by, current_months, "
    "recommended_months, action, worst_ratio, jobs_considered, rationale, "
    "decision, decided_by, decided_on, decision_note"
)


def record_review(
    store: Store,
    *,
    actor: str,
    code: str,
    instrument_id: int,
    reviewed_on: str,
    recent_jobs: int = 3,
) -> IntervalReview:
    """Freeze today's interval advice for one instrument as a review."""
    cleaned = require_code("code", code)
    day = parse_date("reviewed_on", reviewed_on)
    with store.mutation(actor) as actor:
        instrument = get_instrument(store, instrument_id)
        if instrument.status is InstrumentStatus.RETIRED:
            raise ConflictError(f"instrument {instrument.code} is retired")
        advice = interval_advice(store, instrument_id, recent_jobs=recent_jobs)
        records.ensure_unique_code(store, "interval_reviews", cleaned, "interval review")
        review_id = records.insert_fields(
            store,
            "interval_reviews",
            {
                "code": cleaned,
                "instrument_id": instrument_id,
                "reviewed_on": day.isoformat(),
                "reviewed_by": actor,
                "current_months": advice.current_months,
                "recommended_months": advice.recommended_months,
                "action": advice.action,
                "worst_ratio": advice.worst_ratio,
                "jobs_considered": advice.jobs_considered,
                "rationale": advice.rationale,
            },
        )
        records.audit_created(
            store, actor=actor, entity_type="interval_review", entity_id=review_id, code=cleaned
        )
    return get_review(store, review_id)


def get_review(store: Store, review_id: int) -> IntervalReview:
    return records.get_record(
        store, IntervalReview, "interval_reviews", _COLUMNS, review_id, "interval review"
    )


def list_reviews(
    store: Store,
    *,
    instrument_id: int | None = None,
    decision: str | None = None,
    limit: int | None = None,
    offset: int = 0,
) -> list[IntervalReview]:
    records.validate_status("interval review", decision, DECISIONS)
    return records.list_filtered(
        store,
        IntervalReview,
        "interval_reviews",
        _COLUMNS,
        [("instrument_id", instrument_id), ("decision", decision)],
        "reviewed_on DESC, code",
        page=(limit, offset),
    )
