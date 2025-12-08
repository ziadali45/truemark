"""Criticality assessment, risk scoring and the review queue."""

from datetime import date

import pytest

from helpers import ACTOR, make_completed_job, make_customer, make_instrument
from truemark.certificates import issue_certificate
from truemark.errors import BlockedError, ValidationError
from truemark.instrument_criticality import (
    assess_criticality,
    get_criticality,
    list_criticality,
    reviews_due,
)
from truemark.instrument_risk import instrument_risk, review_queue
from truemark.instruments import retire_instrument
from truemark.nonconformances import open_nonconformance
from truemark.specs import Severity
from truemark.store import Store


def _assess(store: Store, instrument_id: int, klass: str = "critical") -> object:
    return assess_criticality(
        store,
        actor=ACTOR,
        instrument_id=instrument_id,
        criticality_class=klass,
        rationale="line stops without it",
        assessed_on="2026-12-01",
    )


def test_assessment_defaults_review_by_class(store: Store) -> None:
    customer = make_customer(store)
    instrument = make_instrument(store, customer.id)
    assert get_criticality(store, instrument.id) is None
    assessed = _assess(store, instrument.id)
    assert assessed.review_due_on == date(2027, 6, 1)  # type: ignore[attr-defined]
    reassessed = _assess(store, instrument.id, "low")
    assert reassessed.review_due_on == date(2029, 12, 1)  # type: ignore[attr-defined]
    assert len(list_criticality(store)) == 1
    assert list_criticality(store, criticality_class="critical") == []
    with pytest.raises(ValidationError):
        list_criticality(store, criticality_class="vital")


def test_assessment_refusals(store: Store) -> None:
    customer = make_customer(store)
    instrument = make_instrument(store, customer.id)
    with pytest.raises(ValidationError, match="review_due_on must be after"):
        assess_criticality(
            store,
            actor=ACTOR,
            instrument_id=instrument.id,
            criticality_class="high",
            rationale="important",
            assessed_on="2026-12-01",
            review_due_on="2026-12-01",
        )
    retire_instrument(store, actor=ACTOR, instrument_id=instrument.id)
    with pytest.raises(BlockedError, match="retired"):
        _assess(store, instrument.id)


def test_reviews_due_lists_overdue_first(store: Store) -> None:
    customer = make_customer(store)
    first = make_instrument(store, customer.id, code="CAL-1")
    second = make_instrument(store, customer.id, code="CAL-2")
    _assess(store, first.id, "critical")
    _assess(store, second.id, "low")
    due = reviews_due(store, as_of=date(2027, 7, 1))
    assert [row.instrument_id for row in due] == [first.id]


def test_risk_score_blends_class_overdue_and_history(store: Store) -> None:
    job = make_completed_job(store, as_left="11.5")
    issue_certificate(store, actor=ACTOR, job_id=job.id, number="CERT-F", issued_on="2026-12-11")
    open_nonconformance(
        store,
        actor=ACTOR,
        job_id=job.id,
        code="NC-1",
        opened_on="2026-12-12",
        severity=Severity.MAJOR,
        description="failed calibration",
    )
    _assess(store, job.instrument_id, "critical")
    row = instrument_risk(store, job.instrument_id, as_of=date(2028, 3, 1))
    assert row.criticality_class == "critical"
    assert row.overdue_days > 60
    assert row.failed_certificates == 1
    assert row.open_nonconformances == 1
    assert row.score >= 70
    assert row.band == "critical"
    assert "critical criticality" in row.factors
    assert "failed certificate" in row.factors


def test_unassessed_instrument_scores_standard_plus(store: Store) -> None:
    customer = make_customer(store)
    instrument = make_instrument(store, customer.id)
    row = instrument_risk(store, instrument.id, as_of=date(2026, 6, 1))
    assert row.criticality_class == "unassessed"
    assert row.score == 24  # 20 unassessed + 4 for the 12-month interval
    assert row.band == "low"
    assert not row.review_overdue


def test_review_queue_orders_by_risk(store: Store) -> None:
    customer = make_customer(store)
    quiet = make_instrument(store, customer.id, code="CAL-1")
    urgent = make_instrument(store, customer.id, code="CAL-2")
    _assess(store, quiet.id, "low")
    _assess(store, urgent.id, "critical")
    queue = review_queue(store, as_of=date(2026, 6, 1))
    assert [row.instrument_code for row in queue] == ["CAL-2", "CAL-1"]
    assert review_queue(store, as_of=date(2026, 6, 1), minimum_score=50) == []
    assert len(review_queue(store, as_of=date(2026, 6, 1), limit=1)) == 1
