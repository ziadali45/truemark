"""Statistical review of replicate sets: Grubbs and Dixon together.

Running a review tests one point's replicates for one phase with
every method whose table covers the sample size — Dixon for
3-10, Grubbs for its tabulated sizes — and stores one review row
per method with the statistic and critical value frozen. A
flagged review is evidence, not a verdict: the job cannot
complete while a review is flagged or held (see
``outlier_workflow`` for the hold/release/confirm decisions),
because certifying over an unexplained wild reading is exactly
what the review exists to prevent.
"""

from datetime import date
from decimal import Decimal
from typing import NamedTuple

from truemark.dates import parse_date
from truemark.dixon import dixon_test
from truemark.errors import ConflictError, ValidationError
from truemark.grubbs import grubbs_test
from truemark.jobs import get_job
from truemark.measurements import get_point
from truemark.records import audit_change, get_record, insert_fields
from truemark.replicates import PHASES, replicate_values
from truemark.store import Store
from truemark.validation import decimal_text, require_choice

STATUSES = ("clear", "flagged", "held", "released", "confirmed")
OPEN_STATUSES = ("flagged", "held")
_COLUMNS = (
    "id, job_id, point_id, phase, method, sample_size, suspect_value, "
    "statistic, critical_value, status, reviewed_by, reviewed_on, "
    "decided_by, decided_on, decision_note"
)


class OutlierReview(NamedTuple):
    id: int
    job_id: int
    point_id: int
    phase: str
    method: str
    sample_size: int
    suspect_value: Decimal
    statistic: Decimal
    critical_value: Decimal
    status: str
    reviewed_by: str
    reviewed_on: date
    decided_by: str
    decided_on: date | None
    decision_note: str


def get_review(store: Store, review_id: int) -> OutlierReview:
    return get_record(
        store, OutlierReview, "outlier_reviews", _COLUMNS, review_id, "outlier review"
    )


def _open_review_exists(store: Store, point_id: int, phase: str) -> bool:
    row = store.query_one(
        "SELECT id FROM outlier_reviews WHERE point_id = ? AND phase = ?"
        " AND status IN ('flagged', 'held')",
        (point_id, phase),
    )
    return row is not None


def _method_outcomes(values: list[Decimal]) -> list[tuple[str, Decimal, Decimal, Decimal, bool]]:
    """(method, suspect, statistic, critical, is_outlier) per applicable test."""
    outcomes: list[tuple[str, Decimal, Decimal, Decimal, bool]] = []
    try:
        grubbs = grubbs_test(values)
    except ValidationError:
        grubbs = None
    if grubbs is not None:
        outcomes.append(
            ("grubbs", grubbs.suspect, grubbs.statistic, grubbs.critical, grubbs.is_outlier)
        )
    if 3 <= len(values) <= 10:
        dixon = dixon_test(values)
        outcomes.append(("dixon", dixon.suspect, dixon.statistic, dixon.critical, dixon.is_outlier))
    return outcomes


def review_point(
    store: Store, *, actor: str, point_id: int, phase: str, reviewed_on: str
) -> list[OutlierReview]:
    """Test one replicate set and store a review row per method."""
    chosen = require_choice("phase", phase, PHASES)
    day = parse_date("reviewed_on", reviewed_on)
    values = replicate_values(store, point_id, phase=chosen)
    if len(values) < 3:
        raise ValidationError(f"outlier review needs at least 3 replicates, got {len(values)}")
    if len(set(values)) == 1:
        raise ValidationError("all replicates identical; nothing to test")
    outcomes = _method_outcomes(values)
    if not outcomes:
        raise ValidationError(
            f"no outlier table covers {len(values)} replicates; "
            "add or remove replicates to reach a tabulated size"
        )
    review_ids: list[int] = []
    with store.mutation(actor) as actor:
        point = get_point(store, point_id)
        job = get_job(store, point.job_id)
        if _open_review_exists(store, point_id, chosen):
            raise ConflictError(
                f"point {point.label} already has an open outlier review "
                f"for {chosen}; decide it before re-running"
            )
        for method, suspect, statistic, critical, is_outlier in outcomes:
            review_ids.append(
                insert_fields(
                    store,
                    "outlier_reviews",
                    {
                        "job_id": job.id,
                        "point_id": point_id,
                        "phase": chosen,
                        "method": method,
                        "sample_size": len(values),
                        "suspect_value": decimal_text(suspect),
                        "statistic": decimal_text(statistic),
                        "critical_value": decimal_text(critical),
                        "status": "flagged" if is_outlier else "clear",
                        "reviewed_by": actor,
                        "reviewed_on": day.isoformat(),
                    },
                )
            )
        flagged = sum(1 for outcome in outcomes if outcome[4])
        audit_change(
            store,
            actor,
            "measurement.outlier_review",
            "job",
            job.id,
            f"{job.code}:{point.label} {chosen} n={len(values)} flagged={flagged}",
        )
    return [get_review(store, review_id) for review_id in review_ids]
