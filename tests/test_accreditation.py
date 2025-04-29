"""Accreditation scope, CMC claim checks and assessments."""

from datetime import date
from decimal import Decimal

import pytest

from helpers import ACTOR
from truemark.accreditation import create_scope
from truemark.accreditation_assessments import list_assessments, record_assessment
from truemark.accreditation_checks import check_claim, list_scopes, set_scope_status
from truemark.errors import ConflictError
from truemark.store import Store


def make_scope(store: Store, code: str = "SCOPE-LEN") -> int:
    scope = create_scope(
        store,
        actor=ACTOR,
        code=code,
        parameter="length",
        range_low="0",
        range_high="300",
        unit="mm",
        cmc_value="0.01",
        valid_from="2026-01-01",
        valid_to="2028-12-31",
        accrediting_body="National Accreditation Body",
    )
    return scope.id


def test_claim_within_and_below_cmc(store: Store) -> None:
    make_scope(store)
    ok = check_claim(
        store,
        parameter="length",
        value="150",
        unit="mm",
        claimed_uncertainty="0.02",
        on=date(2026, 12, 25),
    )
    assert ok.accredited
    assert ok.cmc == Decimal("0.01")
    below = check_claim(
        store,
        parameter="length",
        value="150",
        unit="mm",
        claimed_uncertainty="0.005",
        on=date(2026, 12, 25),
    )
    assert not below.accredited
    assert "below CMC" in below.reason
    outside = check_claim(
        store,
        parameter="length",
        value="500",
        unit="mm",
        claimed_uncertainty="0.02",
        on=date(2026, 12, 25),
    )
    assert not outside.accredited
    assert outside.scope_code == ""


def test_overlap_refused_and_relative_cmc(store: Store) -> None:
    make_scope(store)
    with pytest.raises(ConflictError, match="already covers"):
        create_scope(
            store,
            actor=ACTOR,
            code="SCOPE-LEN-2",
            parameter="length",
            range_low="200",
            range_high="400",
            unit="mm",
            cmc_value="0.02",
            valid_from="2026-01-01",
        )
    mass = create_scope(
        store,
        actor=ACTOR,
        code="SCOPE-MASS",
        parameter="mass",
        range_low="0",
        range_high="1000",
        unit="g",
        cmc_value="50",
        cmc_kind="relative_ppm",
        valid_from="2026-01-01",
    )
    # 50 ppm of 200 g = 0.01 g.
    assert mass.cmc_at(Decimal("200")) == Decimal("0.01")


def test_status_and_assessment_suspension(store: Store) -> None:
    scope_id = make_scope(store)
    assessment = record_assessment(
        store,
        actor=ACTOR,
        scope_id=scope_id,
        assessed_on="2026-11-01",
        assessor="External assessor",
        outcome="suspended",
        next_assessment_on="2027-05-01",
    )
    assert assessment.outcome == "suspended"
    assert list_scopes(store, status="suspended")[0].id == scope_id
    assert len(list_assessments(store, scope_id)) == 1
    restored = set_scope_status(store, actor=ACTOR, scope_id=scope_id, status="active")
    assert restored.status == "active"
    with pytest.raises(ConflictError, match="already active"):
        set_scope_status(store, actor=ACTOR, scope_id=scope_id, status="active")
