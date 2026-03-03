"""Inter-branch transfer pricing rules, charges and settlement."""

import pytest

from helpers import ACTOR
from truemark.branches import create_branch, set_branch_active
from truemark.errors import BlockedError, ConflictError, ValidationError
from truemark.store import Store
from truemark.transfer_pricing import applicable_rule, create_rule, list_rules, quote_charge


def _branches(store: Store) -> tuple[int, int]:
    cairo = create_branch(store, actor=ACTOR, code="CAI-1", name="Cairo")
    alex = create_branch(store, actor=ACTOR, code="ALX-1", name="Alexandria")
    return cairo.id, alex.id


def _rule(store: Store, from_id: int, to_id: int, code: str = "TP-CAL") -> int:
    rule = create_rule(
        store,
        actor=ACTOR,
        code=code,
        from_branch_id=from_id,
        to_branch_id=to_id,
        service_kind="calibration",
        markup_bps=1250,
        fixed_fee_cents=500,
        effective_on="2026-01-01",
        expires_on="2026-12-31",
    )
    return rule.id


def test_rule_creation_and_overlap_refusal(store: Store) -> None:
    cairo, alex = _branches(store)
    rule_id = _rule(store, cairo, alex)
    assert [rule.code for rule in list_rules(store, active_only=True)] == ["TP-CAL"]
    with pytest.raises(ConflictError, match="already covers"):
        _rule(store, cairo, alex, code="TP-DUP")
    reverse = create_rule(
        store,
        actor=ACTOR,
        code="TP-REV",
        from_branch_id=alex,
        to_branch_id=cairo,
        service_kind="calibration",
        markup_bps=1000,
        effective_on="2026-06-01",
    )
    assert reverse.fixed_fee_cents == 0
    assert len(list_rules(store, service_kind="calibration")) == 2
    assert rule_id == 1


def test_rule_validation_refusals(store: Store) -> None:
    cairo, alex = _branches(store)
    base = {
        "actor": ACTOR,
        "code": "TP-X",
        "from_branch_id": cairo,
        "to_branch_id": alex,
        "service_kind": "calibration",
        "markup_bps": 500,
        "effective_on": "2026-01-01",
    }
    with pytest.raises(ValidationError, match="markup_bps"):
        create_rule(store, **{**base, "markup_bps": 10001})
    with pytest.raises(ValidationError, match="two different"):
        create_rule(store, **{**base, "to_branch_id": cairo})
    with pytest.raises(ValidationError, match="expires_on"):
        create_rule(store, **{**base, "expires_on": "2025-12-31"})
    with pytest.raises(ValidationError, match="service_kind"):
        create_rule(store, **{**base, "service_kind": "shipping"})
    set_branch_active(store, actor=ACTOR, branch_id=alex, active=False)
    with pytest.raises(BlockedError, match="inactive"):
        create_rule(store, **base)


def test_quote_rounds_markup_half_up(store: Store) -> None:
    cairo, alex = _branches(store)
    _rule(store, cairo, alex)
    rule = applicable_rule(
        store, from_branch_id=cairo, to_branch_id=alex, service_kind="calibration", on="2026-05-01"
    )
    quote = quote_charge(rule, 10001)
    assert quote.markup_cents == 1250
    assert quote.fee_cents == 500
    assert quote.total_cents == 11751
    with pytest.raises(BlockedError, match="no transfer price rule"):
        applicable_rule(
            store,
            from_branch_id=cairo,
            to_branch_id=alex,
            service_kind="repair",
            on="2026-05-01",
        )
    with pytest.raises(BlockedError, match="no transfer price rule"):
        applicable_rule(
            store,
            from_branch_id=cairo,
            to_branch_id=alex,
            service_kind="calibration",
            on="2027-01-01",
        )
