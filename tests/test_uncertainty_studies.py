"""Uncertainty studies: frozen criteria, verdict, separated sign-off."""

from decimal import Decimal

import pytest

from helpers import ACTOR
from truemark.errors import BlockedError, ConflictError, ValidationError
from truemark.store import Store
from truemark.uncertainty_studies import (
    add_observation,
    assess_study,
    create_study,
    list_observations,
    list_studies,
    sign_off_study,
    study_summary,
    submit_study,
)


def _study(store: Store, code: str = "US-1") -> int:
    """A length study: target 0.10 mm, bias cap 0.02, RSD cap 20%."""
    study = create_study(
        store,
        actor=ACTOR,
        code=code,
        title="Caliper uncertainty",
        measurand="length",
        unit="mm",
        method_ref="PROC-CAL",
        target_uncertainty="0.10",
        max_bias="0.02",
        max_rsd_pct="20",
        min_observations=3,
        planned_on="2026-12-01",
        due_on="2026-12-31",
    )
    return study.id


def _observe(store: Store, study_id: int, label: str, estimate: str, bias: str) -> None:
    add_observation(
        store,
        actor=ACTOR,
        study_id=study_id,
        label=label,
        observed_uncertainty=estimate,
        bias=bias,
        recorded_on="2026-12-05",
    )


def test_study_creation_freezes_criteria(store: Store) -> None:
    study_id = _study(store)
    rows = list_studies(store, status="planned")
    assert [row.code for row in rows] == ["US-1"]
    assert rows[0].target_uncertainty == Decimal("0.1")
    assert rows[0].owner == ACTOR
    assessment = assess_study(store, study_id)
    assert assessment.verdict == "incomplete"
    assert assessment.observations == 0
    assert assessment.mean_uncertainty is None


def test_study_validation_refusals(store: Store) -> None:
    base = {
        "actor": ACTOR,
        "code": "US-X",
        "title": "T",
        "measurand": "mass",
        "unit": "g",
        "method_ref": "M",
        "target_uncertainty": "0.1",
        "max_bias": "0.02",
        "max_rsd_pct": "20",
        "min_observations": 3,
        "planned_on": "2026-12-01",
    }
    with pytest.raises(ValidationError, match="max_rsd_pct"):
        create_study(store, **{**base, "max_rsd_pct": "120"})
    with pytest.raises(ValidationError, match="at least 3"):
        create_study(store, **{**base, "min_observations": 2})
    with pytest.raises(ValidationError, match="due_on"):
        create_study(store, **{**base, "due_on": "2026-11-01"})
    with pytest.raises(ValidationError, match="target_uncertainty"):
        create_study(store, **{**base, "target_uncertainty": "0"})


def test_observations_move_to_collecting_and_dedupe(store: Store) -> None:
    study_id = _study(store)
    _observe(store, study_id, "R1", "0.08", "0.01")
    assert list_studies(store, status="collecting")[0].code == "US-1"
    with pytest.raises(ConflictError, match="already used"):
        _observe(store, study_id, "R1", "0.07", "0.00")
    _observe(store, study_id, "R2", "0.09", "-0.015")
    assert [row.label for row in list_observations(store, study_id)] == ["R1", "R2"]


def test_passing_study_sign_off_by_non_owner(store: Store) -> None:
    study_id = _study(store)
    _observe(store, study_id, "R1", "0.08", "0.01")
    _observe(store, study_id, "R2", "0.09", "-0.01")
    with pytest.raises(BlockedError, match="2 of 3"):
        submit_study(store, actor=ACTOR, study_id=study_id, submitted_on="2026-12-06")
    _observe(store, study_id, "R3", "0.10", "0.005")
    assessment = assess_study(store, study_id)
    assert assessment.verdict == "pass"
    assert assessment.mean_uncertainty == Decimal("0.09")
    assert assessment.worst_bias == Decimal("0.01")
    submitted = submit_study(store, actor=ACTOR, study_id=study_id, submitted_on="2026-12-07")
    assert submitted.status == "in_review"
    with pytest.raises(BlockedError, match="observations closed"):
        _observe(store, study_id, "R4", "0.08", "0.00")
    with pytest.raises(BlockedError, match="cannot sign off their own"):
        sign_off_study(
            store,
            actor=ACTOR,
            study_id=study_id,
            outcome="approved",
            signed_on="2026-12-08",
            conclusion="Looks fine to me",
        )
    signed = sign_off_study(
        store,
        actor="qm",
        study_id=study_id,
        outcome="approved",
        signed_on="2026-12-08",
        conclusion="Criteria met on all replicates",
    )
    assert signed.status == "approved" and signed.signed_by == "qm"


def test_failing_study_cannot_be_approved_but_can_be_rejected(store: Store) -> None:
    study_id = _study(store, code="US-FAIL")
    _observe(store, study_id, "R1", "0.08", "0.01")
    _observe(store, study_id, "R2", "0.14", "0.03")
    _observe(store, study_id, "R3", "0.09", "0.00")
    assessment = assess_study(store, study_id)
    assert assessment.verdict == "fail"
    assert assessment.within_target is False
    assert assessment.bias_within_cap is False
    submit_study(store, actor=ACTOR, study_id=study_id, submitted_on="2026-12-07")
    with pytest.raises(BlockedError, match="verdict is fail"):
        sign_off_study(
            store,
            actor="qm",
            study_id=study_id,
            outcome="approved",
            signed_on="2026-12-08",
            conclusion="Approve anyway",
        )
    rejected = sign_off_study(
        store,
        actor="qm",
        study_id=study_id,
        outcome="rejected",
        signed_on="2026-12-08",
        conclusion="One replicate blew the budget",
    )
    assert rejected.status == "rejected"


def test_study_summary_counts_overdue_open_studies(store: Store) -> None:
    _study(store, code="US-LATE")
    summary = {row.status: row for row in study_summary(store, as_of="2027-01-15")}
    assert summary["planned"].studies == 1
    assert summary["planned"].overdue == 1
    assert summary["approved"].studies == 0
    with pytest.raises(ValidationError, match="outcome"):
        sign_off_study(
            store,
            actor="qm",
            study_id=1,
            outcome="maybe",
            signed_on="2027-01-16",
            conclusion="Undecided",
        )
