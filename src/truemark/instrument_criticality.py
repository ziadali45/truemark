"""Equipment criticality assessment.

Criticality is a judgement about consequence — what breaks if this
instrument is wrong or unavailable — recorded with a rationale and
a review date, not derived silently from usage. The class drives
how often the assessment itself is reviewed and weights the risk
score in instrument_risk. Reassessment replaces the row; the
audit trail keeps the history.
"""

from datetime import date
from typing import NamedTuple

from truemark import records
from truemark.dates import add_months, optional_date, parse_date
from truemark.errors import BlockedError, ValidationError
from truemark.instruments import get_instrument
from truemark.specs import InstrumentStatus
from truemark.store import Store
from truemark.validation import require_choice, require_text

CLASSES = ("critical", "high", "standard", "low")
REVIEW_MONTHS = {"critical": 6, "high": 12, "standard": 24, "low": 36}
CLASS_WEIGHT = {"critical": 40, "high": 30, "standard": 15, "low": 5}
_COLUMNS = "instrument_id, criticality_class, rationale, assessed_on, assessed_by, review_due_on"


class Criticality(NamedTuple):
    instrument_id: int
    criticality_class: str
    rationale: str
    assessed_on: date
    assessed_by: str
    review_due_on: date


def assess_criticality(
    store: Store,
    *,
    actor: str,
    instrument_id: int,
    criticality_class: str,
    rationale: str,
    assessed_on: str,
    review_due_on: str | None = None,
) -> Criticality:
    """Record or replace an assessment; retired instruments refuse."""
    cleaned_class = require_choice("criticality_class", criticality_class, CLASSES)
    cleaned_rationale = require_text("rationale", rationale, max_length=500)
    assessed = parse_date("assessed_on", assessed_on)
    review_due = optional_date("review_due_on", review_due_on)
    if review_due is None:
        review_due = add_months(assessed, REVIEW_MONTHS[cleaned_class])
    elif review_due <= assessed:
        raise ValidationError("review_due_on must be after assessed_on")
    with store.mutation(actor) as actor:
        instrument = get_instrument(store, instrument_id)
        if instrument.status is InstrumentStatus.RETIRED:
            raise BlockedError(f"instrument {instrument.code} is retired")
        store.execute(
            "INSERT INTO instrument_criticality"
            " (instrument_id, criticality_class, rationale, assessed_on,"
            " assessed_by, review_due_on) VALUES (?, ?, ?, ?, ?, ?)"
            " ON CONFLICT(instrument_id) DO UPDATE SET"
            " criticality_class = excluded.criticality_class,"
            " rationale = excluded.rationale,"
            " assessed_on = excluded.assessed_on,"
            " assessed_by = excluded.assessed_by,"
            " review_due_on = excluded.review_due_on",
            (
                instrument_id,
                cleaned_class,
                cleaned_rationale,
                assessed.isoformat(),
                actor,
                review_due.isoformat(),
            ),
        )
        records.audit_change(
            store,
            actor,
            "instrument.criticality",
            "instrument",
            instrument_id,
            f"{instrument.code}: {cleaned_class} review {review_due.isoformat()}",
        )
    assessed_row = get_criticality(store, instrument_id)
    if assessed_row is None:  # pragma: no cover - just written in this transaction
        raise BlockedError("criticality assessment was not recorded")
    return assessed_row


def get_criticality(store: Store, instrument_id: int) -> Criticality | None:
    get_instrument(store, instrument_id)
    return records.get_optional(
        store, Criticality, "instrument_criticality", _COLUMNS, "instrument_id", instrument_id
    )


def list_criticality(store: Store, *, criticality_class: str | None = None) -> list[Criticality]:
    if criticality_class is not None:
        require_choice("criticality_class", criticality_class, CLASSES)
    where, params = records.where_clause([("criticality_class", criticality_class)])
    return records.list_records(
        store,
        Criticality,
        f"SELECT {_COLUMNS} FROM instrument_criticality{where}"
        " ORDER BY review_due_on, instrument_id",
        params,
    )


def reviews_due(store: Store, *, as_of: date) -> list[Criticality]:
    """Assessments whose review date has arrived, most overdue first."""
    return records.list_records(
        store,
        Criticality,
        f"SELECT {_COLUMNS} FROM instrument_criticality"
        " WHERE review_due_on <= ? ORDER BY review_due_on, instrument_id",
        (as_of.isoformat(),),
    )
