"""Intercomparison lifecycle and En-number assessment."""

from decimal import Decimal

import pytest

from helpers import ACTOR
from truemark.errors import BlockedError, ConflictError, ValidationError
from truemark.intercomparison_assessment import assess_intercomparison, assessment_summary
from truemark.intercomparisons import (
    Intercomparison,
    cancel_intercomparison,
    close_intercomparison,
    list_intercomparisons,
    list_results,
    open_intercomparison,
    record_result,
)
from truemark.store import Store


def _open(
    store: Store,
    code: str = "IC-1",
    opened_on: str = "2026-12-01",
    closes_on: str = "2027-01-31",
) -> Intercomparison:
    return open_intercomparison(
        store,
        actor=ACTOR,
        code=code,
        measurand="gauge block length",
        unit="mm",
        title="Gauge block round",
        reference_value="25.000",
        reference_uncertainty="0.004",
        opened_on=opened_on,
        closes_on=closes_on,
    )


def _result(
    store: Store,
    comparison_id: int,
    participant: str,
    value: str,
    reported_on: str = "2026-12-20",
) -> None:
    record_result(
        store,
        actor=ACTOR,
        intercomparison_id=comparison_id,
        participant=participant,
        value=value,
        uncertainty="0.003",
        reported_on=reported_on,
    )


def _close(
    store: Store, comparison_id: int, closed_on: str = "2027-02-01", note: str = "all results in"
) -> Intercomparison:
    return close_intercomparison(
        store, actor=ACTOR, intercomparison_id=comparison_id, closed_on=closed_on, note=note
    )


def test_assessment_scores_against_reference(store: Store) -> None:
    comparison = _open(store)
    _result(store, comparison.id, "lab-a", "25.004")
    _result(store, comparison.id, "lab-b", "25.012")
    assessed = assess_intercomparison(store, comparison.id)
    # Combined uncertainty is 0.005: lab-b is 2.4 En out, lab-a 0.8.
    assert [row.participant for row in assessed] == ["lab-b", "lab-a"]
    assert assessed[0].en_number == Decimal("2.4")
    assert assessed[0].verdict == "unsatisfactory"
    assert assessed[1].en_number == Decimal("0.8")
    assert assessed[1].verdict == "satisfactory"
    summary = assessment_summary(store, comparison.id)
    assert (summary.participants, summary.satisfactory, summary.unsatisfactory) == (2, 1, 1)
    assert summary.largest_abs_en == Decimal("2.4")
    assert summary.mean_difference == Decimal("0.008")
    closed = _close(store, comparison.id)
    assert closed.status == "closed" and closed.closed_on is not None
    assert [row.code for row in list_intercomparisons(store, status="closed")] == ["IC-1"]
    with pytest.raises(BlockedError, match="closed"):
        _result(store, comparison.id, "lab-c", "25.001")


def test_result_refusals_and_cancel(store: Store) -> None:
    comparison = _open(store)
    _result(store, comparison.id, "lab-a", "25.001")
    with pytest.raises(ConflictError, match="already reported"):
        _result(store, comparison.id, "lab-a", "25.002")
    with pytest.raises(BlockedError, match="at least two"):
        _close(store, comparison.id, "2027-01-15", "early")
    with pytest.raises(ValidationError, match="outside"):
        _result(store, comparison.id, "lab-b", "25.0", "2027-02-05")
    cancelled = cancel_intercomparison(
        store,
        actor=ACTOR,
        intercomparison_id=comparison.id,
        closed_on="2027-01-20",
        note="artefact damaged in transit",
    )
    assert cancelled.status == "cancelled"
    assert [row.participant for row in list_results(store, comparison.id)] == ["lab-a"]
    with pytest.raises(ValidationError, match="unknown intercomparison status"):
        list_intercomparisons(store, status="pending")


def test_open_refusals(store: Store) -> None:
    _open(store)
    with pytest.raises(ConflictError, match="already exists"):
        _open(store)
    with pytest.raises(ValidationError, match="precedes opened_on"):
        _open(store, "IC-2", opened_on="2026-12-10", closes_on="2026-12-01")
