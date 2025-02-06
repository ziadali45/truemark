"""PT rounds, participant scoring and corrective-action linkage."""

from decimal import Decimal

import pytest

from helpers import ACTOR, make_job
from truemark.errors import BlockedError, ConflictError, InvalidTransitionError, ValidationError
from truemark.proficiency import close_round, create_round, list_rounds, open_round
from truemark.proficiency_results import (
    list_results,
    raise_nonconformance,
    record_result,
    scored_results,
    set_corrective_action,
)
from truemark.store import Store


def _round(store: Store, code: str = "PT-2026-1") -> int:
    pt_round = create_round(
        store,
        actor=ACTOR,
        code=code,
        title="Mass comparison",
        measurand="mass",
        unit="g",
        assigned_value="100.00",
        assigned_uncertainty="0.04",
        sigma_pt="0.15",
        provider="National PT provider",
    )
    open_round(store, actor=ACTOR, round_id=pt_round.id, opened_on="2026-11-01")
    return pt_round.id


def _result(store: Store, round_id: int, participant: str, value: str, **kw: object) -> int:
    result = record_result(
        store,
        actor=ACTOR,
        round_id=round_id,
        participant_code=participant,
        value=value,
        uncertainty="0.03",
        reported_on="2026-11-20",
        **kw,  # type: ignore[arg-type]
    )
    return result.id


def test_round_lifecycle_and_validation(store: Store) -> None:
    with pytest.raises(ValidationError):
        create_round(
            store,
            actor=ACTOR,
            code="PT-X",
            title="t",
            measurand="mass",
            unit="g",
            assigned_value="1",
            assigned_uncertainty="0.1",
            sigma_pt="0",
        )
    round_id = _round(store)
    assert [r.code for r in list_rounds(store, status="open")] == ["PT-2026-1"]
    with pytest.raises(InvalidTransitionError):
        open_round(store, actor=ACTOR, round_id=round_id, opened_on="2026-11-02")
    closed = close_round(store, actor=ACTOR, round_id=round_id, closed_on="2026-12-01")
    assert closed.status == "closed"
    with pytest.raises(BlockedError, match="not open"):
        _result(store, round_id, "LAB-A", "100.1")
    with pytest.raises(ValidationError):
        list_rounds(store, status="archived")


def test_scored_results_verdicts_and_outlier(store: Store) -> None:
    round_id = _round(store)
    _result(store, round_id, "LAB-A", "100.10")
    _result(store, round_id, "LAB-B", "100.38")
    _result(store, round_id, "LAB-C", "99.95")
    _result(store, round_id, "LAB-D", "100.05")
    _result(store, round_id, "LAB-E", "100.02")
    _result(store, round_id, "OWN", "100.60", is_own_lab=True)
    scored = {s.participant_code: s for s in scored_results(store, round_id)}
    assert scored["LAB-A"].z_score == Decimal("0.6666666666666666666666666667")
    assert scored["LAB-A"].verdict == "satisfactory"
    assert scored["LAB-B"].verdict == "questionable"
    assert scored["OWN"].z_score == Decimal("4")
    assert scored["OWN"].verdict == "unsatisfactory"
    assert scored["OWN"].outlier is True
    assert scored["LAB-A"].outlier is False
    assert len(list_results(store, round_id)) == 6
    with pytest.raises(ConflictError):
        _result(store, round_id, "LAB-A", "100.11")


def test_corrective_action_and_nc_linkage(store: Store) -> None:
    round_id = _round(store)
    own_id = _result(store, round_id, "OWN", "100.60", is_own_lab=True)
    good_id = _result(store, round_id, "LAB-A", "100.05")
    job = make_job(store)
    updated = set_corrective_action(
        store, actor=ACTOR, result_id=own_id, action="Recalibrate balance, retrain staff"
    )
    assert "Recalibrate" in updated.corrective_action
    with pytest.raises(BlockedError, match="satisfactory"):
        raise_nonconformance(
            store,
            actor=ACTOR,
            result_id=good_id,
            job_id=job.id,
            code="NC-PT-0",
            opened_on="2026-12-05",
        )
    linked = raise_nonconformance(
        store, actor=ACTOR, result_id=own_id, job_id=job.id, code="NC-PT-1", opened_on="2026-12-05"
    )
    assert linked.nonconformance_id is not None
    nc = store.query_one(
        "SELECT description FROM nonconformances WHERE id = ?", (linked.nonconformance_id,)
    )
    assert nc is not None and "PT-2026-1" in str(nc["description"])
    with pytest.raises(ConflictError):
        raise_nonconformance(
            store,
            actor=ACTOR,
            result_id=own_id,
            job_id=job.id,
            code="NC-PT-2",
            opened_on="2026-12-06",
        )
