"""Audit readiness checklists: seeding, evidence, closing, reports."""

import pytest

from helpers import ACTOR
from truemark import readiness
from truemark.errors import BlockedError, NotFoundError, ValidationError
from truemark.store import Store

REQUIRED_KEYS = (
    "scope-current",
    "cmc-evidence",
    "personnel-authorizations",
    "equipment-calibrated",
    "traceability-chain",
    "internal-audit-done",
)


def _open(store: Store, code: str = "RDY-1", owner: str = "sam") -> readiness.Readiness:
    return readiness.open_readiness(
        store,
        actor=ACTOR,
        code=code,
        accrediting_body="National Accreditation Council",
        owner=owner,
        opened_on="2027-01-05",
        audit_on="2027-03-01",
    )


def _complete(
    store: Store, readiness_id: int, key: str, evidence: str, on: str = "2027-01-20"
) -> readiness.ReadinessItem:
    return readiness.complete_item(
        store,
        actor=ACTOR,
        readiness_id=readiness_id,
        item_key=key,
        checked_on=on,
        evidence=evidence,
    )


def _complete_required(store: Store, readiness_id: int) -> None:
    for key in REQUIRED_KEYS:
        _complete(store, readiness_id, key, f"evidence file for {key}", on="2027-02-01")


def test_open_seeds_standard_checklist(store: Store) -> None:
    checklist = _open(store)
    assert checklist.status == "open" and checklist.owner == "sam"
    items = readiness.list_items(store, checklist.id)
    assert len(items) == 8
    assert [item.item_key for item in items if item.required] == list(REQUIRED_KEYS)
    assert all(item.status == "pending" for item in items)
    score = readiness.readiness_score(store, checklist.id)
    assert (score.required_total, score.required_done, score.score_pct) == (6, 0, 0)
    assert score.blockers == REQUIRED_KEYS
    assert [row.code for row in readiness.list_readiness(store, status="open")] == ["RDY-1"]
    with pytest.raises(ValidationError, match=r"audit_on .* precedes"):
        readiness.open_readiness(
            store,
            actor=ACTOR,
            code="RDY-BAD",
            accrediting_body="Council",
            owner="sam",
            opened_on="2027-02-01",
            audit_on="2027-01-01",
        )


def test_complete_and_waive_rules(store: Store) -> None:
    checklist = _open(store)
    done = _complete(store, checklist.id, "scope-current", "scope register rev 12")
    assert done.status == "done" and done.checked_by == ACTOR
    with pytest.raises(BlockedError, match="already done"):
        _complete(store, checklist.id, "scope-current", "again", on="2027-01-21")
    with pytest.raises(BlockedError, match="cannot be waived"):
        readiness.waive_item(
            store,
            actor=ACTOR,
            readiness_id=checklist.id,
            item_key="cmc-evidence",
            reason="no time",
            checked_on="2027-01-21",
        )
    waived = readiness.waive_item(
        store,
        actor=ACTOR,
        readiness_id=checklist.id,
        item_key="management-review",
        reason="review cycle moved to April",
        checked_on="2027-01-21",
    )
    assert waived.status == "waived"
    score = readiness.readiness_score(store, checklist.id)
    assert score.required_done == 1 and score.optional_waived == 1
    assert score.score_pct == 16
    with pytest.raises(NotFoundError, match="not found"):
        _complete(store, checklist.id, "coffee-order", "beans", on="2027-01-21")


def test_close_refused_until_required_done(store: Store) -> None:
    checklist = _open(store)
    with pytest.raises(BlockedError, match="required items still pending"):
        readiness.close_readiness(
            store,
            actor=ACTOR,
            readiness_id=checklist.id,
            closed_on="2027-02-15",
            note="ready",
        )
    _complete_required(store, checklist.id)
    assert readiness.blockers(store, checklist.id) == []
    closed = readiness.close_readiness(
        store,
        actor=ACTOR,
        readiness_id=checklist.id,
        closed_on="2027-02-15",
        note="evidence pack complete",
    )
    assert closed.status == "ready"
    with pytest.raises(BlockedError, match="is ready"):
        _complete(store, checklist.id, "records-retention", "late", on="2027-02-16")
