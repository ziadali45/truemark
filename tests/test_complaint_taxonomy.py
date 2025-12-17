"""Complaint root-cause taxonomy: classification, trend, refusals."""

from datetime import date

import pytest

from helpers import ACTOR, make_customer
from truemark.complaints import receive_complaint
from truemark.complaints_taxonomy import (
    classification_trend,
    classify_complaint,
    get_classification,
    taxonomy_rows,
    taxonomy_summary,
    unclassified_complaints,
)
from truemark.complaints_workflow import (
    acknowledge_complaint,
    investigate_complaint,
    reject_complaint,
)
from truemark.errors import BlockedError, NotFoundError, ValidationError
from truemark.store import Store


def _receive(store: Store, code: str, received_on: str = "2026-12-01") -> int:
    customer = make_customer(store, code=f"CUST-{code}")
    complaint = receive_complaint(
        store,
        actor=ACTOR,
        code=code,
        customer_id=customer.id,
        received_on=received_on,
        channel="email",
        category="result",
        description="Result looks wrong",
        severity="major",
    )
    return complaint.id


def _investigating(store: Store, code: str, received_on: str = "2026-12-01") -> int:
    complaint_id = _receive(store, code, received_on)
    acknowledge_complaint(store, actor=ACTOR, complaint_id=complaint_id, on=received_on)
    investigate_complaint(store, actor=ACTOR, complaint_id=complaint_id, on=received_on)
    return complaint_id


def _classify(store: Store, complaint_id: int, category: str, subcategory: str) -> None:
    classify_complaint(
        store,
        actor=ACTOR,
        complaint_id=complaint_id,
        root_cause_category=category,
        subcategory=subcategory,
        classified_on="2026-12-21",
        rationale="Investigation evidence",
    )


def test_classify_and_reclassify(store: Store) -> None:
    complaint_id = _investigating(store, "CMP-T1")
    assert [row.complaint_code for row in unclassified_complaints(store)] == ["CMP-T1"]
    with pytest.raises(NotFoundError):
        get_classification(store, complaint_id)
    _classify(store, complaint_id, "equipment", "instrument_drift")
    row = get_classification(store, complaint_id)
    assert (row.root_cause_category, row.classified_by) == ("equipment", ACTOR)
    assert unclassified_complaints(store) == []
    _classify(store, complaint_id, "method", "procedure_gap")
    assert get_classification(store, complaint_id).subcategory == "procedure_gap"
    assert len(taxonomy_rows()) == 29


def test_classification_refusals(store: Store) -> None:
    complaint_id = _receive(store, "CMP-T2")
    with pytest.raises(BlockedError):
        _classify(store, complaint_id, "management", "pricing")
    reject_complaint(
        store, actor=ACTOR, complaint_id=complaint_id, on="2026-12-02", reason="Amount correct"
    )
    with pytest.raises(BlockedError):
        _classify(store, complaint_id, "management", "pricing")
    other = _investigating(store, "CMP-T3")
    with pytest.raises(ValidationError):
        _classify(store, other, "equipment", "pricing")
    with pytest.raises(ValidationError):
        _classify(store, other, "weather", "rain")
    with pytest.raises(ValidationError):
        classify_complaint(
            store,
            actor=ACTOR,
            complaint_id=other,
            root_cause_category="equipment",
            subcategory="damage",
            classified_on="2026-11-01",
        )
    with pytest.raises(NotFoundError):
        _classify(store, 999, "equipment", "damage")


def test_trend_and_summary_by_period(store: Store) -> None:
    first = _investigating(store, "CMP-T4", received_on="2026-11-05")
    second = _investigating(store, "CMP-T5", received_on="2026-12-05")
    third = _investigating(store, "CMP-T6", received_on="2026-12-20")
    _classify(store, first, "equipment", "instrument_drift")
    _classify(store, second, "equipment", "instrument_drift")
    _classify(store, third, "personnel", "transcription")
    trend = classification_trend(store, since=date(2026, 11, 1), until=date(2026, 12, 31))
    assert [(row.period, row.complaints) for row in trend] == [
        ("2026-11", 1),
        ("2026-12", 1),
        ("2026-12", 1),
    ]
    assert trend[0].share_pct == 33.3
    summary = taxonomy_summary(store, since=date(2026, 12, 1), until=date(2026, 12, 31))
    assert (summary["classified"], summary["eligible"], summary["coverage_pct"]) == (2, 2, 100.0)
    assert summary["by_category"] == {"equipment": 1, "personnel": 1}
    empty = taxonomy_summary(store, since=date(2027, 1, 1), until=date(2027, 1, 31))
    assert empty["coverage_pct"] is None and empty["top_category"] is None
    with pytest.raises(ValidationError):
        classification_trend(store, since=date(2026, 12, 31), until=date(2026, 12, 1))
