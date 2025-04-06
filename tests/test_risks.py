"""Risk register scoring, status and review tracking."""

import pytest

from helpers import ACTOR
from truemark.errors import ValidationError
from truemark.risks import (
    create_risk,
    list_risks,
    overdue_reviews,
    risk_summary,
    set_risk_status,
)
from truemark.store import Store


def test_risk_scoring_and_summary(store: Store) -> None:
    high = create_risk(
        store,
        actor=ACTOR,
        code="RISK-1",
        title="Standard expiry",
        category="technical",
        likelihood=4,
        impact=5,
        owner="alice",
        mitigation="Monthly expiry review",
        review_on="2026-12-01",
    )
    assert high.score == 20
    assert high.band == "high"
    low = create_risk(
        store,
        actor=ACTOR,
        code="RISK-2",
        title="Paper shortage",
        category="operational",
        likelihood=2,
        impact=2,
        owner="bob",
    )
    assert low.band == "low"
    assert [risk.code for risk in list_risks(store)] == ["RISK-1", "RISK-2"]
    summary = risk_summary(store)
    assert summary == {
        "total": 2,
        "open": 2,
        "mitigated": 0,
        "closed": 0,
        "high": 1,
        "medium": 0,
        "low": 1,
    }
    assert [risk.code for risk in overdue_reviews(store, as_of="2026-12-25")] == ["RISK-1"]
    mitigated = set_risk_status(
        store, actor=ACTOR, risk_id=high.id, status="mitigated", review_on="2027-03-01"
    )
    assert mitigated.status == "mitigated"
    assert overdue_reviews(store, as_of="2026-12-25") == []
    with pytest.raises(ValidationError, match="category must be one of"):
        create_risk(
            store,
            actor=ACTOR,
            code="RISK-3",
            title="Bad",
            category="other",
            likelihood=1,
            impact=1,
            owner="alice",
        )
