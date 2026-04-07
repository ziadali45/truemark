"""Inter-branch transfer pricing rules, charges and settlement."""

import pytest

from helpers import ACTOR
from truemark.branches import create_branch, set_branch_active
from truemark.errors import BlockedError, ConflictError, InvalidTransitionError, ValidationError
from truemark.specs import CalibrationJob
from truemark.store import Store
from truemark.transfer_pricing import (
    applicable_rule,
    create_rule,
    deactivate_rule,
    list_charges,
    list_rules,
    quote_charge,
    record_charge,
    route_nets,
    settle_charge,
    settlement_report,
    waive_charge,
)


def _branches(store: Store) -> tuple[int, int]:
    cairo = create_branch(store, actor=ACTOR, code="CAI-1", name="Cairo")
    alex = create_branch(store, actor=ACTOR, code="ALX-1", name="Alexandria")
    return cairo.id, alex.id


def _rule(store: Store, from_id: int, to_id: int, code: str = "TP-CAL") -> int:
    fields = {
        "actor": ACTOR,
        "from_branch_id": from_id,
        "to_branch_id": to_id,
        "code": code,
        "service_kind": "calibration",
        "markup_bps": 1250,
        "fixed_fee_cents": 500,
        "effective_on": "2026-01-01",
        "expires_on": "2026-12-31",
    }
    return create_rule(store, **fields).id  # type: ignore[arg-type]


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
        service_kind="calibration",
        from_branch_id=alex,
        to_branch_id=cairo,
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


def _charge(store: Store, from_id: int, to_id: int, code: str, base: int, on: str) -> int:
    charge = record_charge(
        store,
        actor=ACTOR,
        code=code,
        from_branch_id=from_id,
        to_branch_id=to_id,
        service_kind="calibration",
        base_cents=base,
        charged_on=on,
    )
    return charge.id


def test_charge_lifecycle_and_job_uniqueness(store: Store, job: CalibrationJob) -> None:
    cairo, alex = _branches(store)
    _rule(store, cairo, alex)
    charge = record_charge(
        store,
        actor=ACTOR,
        code="TC-1",
        from_branch_id=cairo,
        to_branch_id=alex,
        service_kind="calibration",
        base_cents=20000,
        charged_on="2026-03-01",
        job_id=job.id,
    )
    assert charge.total_cents == 23000
    assert charge.status == "issued"
    with pytest.raises(ConflictError, match="already has"):
        record_charge(
            store,
            actor=ACTOR,
            code="TC-2",
            from_branch_id=cairo,
            to_branch_id=alex,
            service_kind="calibration",
            base_cents=100,
            charged_on="2026-03-02",
            job_id=job.id,
        )
    waived = waive_charge(store, actor="bob", charge_id=charge.id, on="2026-03-03")
    assert waived.status == "waived" and waived.settled_by == "bob"
    replacement = record_charge(
        store,
        actor=ACTOR,
        code="TC-3",
        from_branch_id=cairo,
        to_branch_id=alex,
        service_kind="calibration",
        base_cents=20000,
        charged_on="2026-03-04",
        job_id=job.id,
    )
    settled = settle_charge(store, actor="bob", charge_id=replacement.id, on="2026-03-10")
    assert settled.status == "settled"
    with pytest.raises(InvalidTransitionError, match="not issued"):
        settle_charge(store, actor="bob", charge_id=replacement.id, on="2026-03-11")
    assert [row.code for row in list_charges(store, status="settled")] == ["TC-3"]


def test_settlement_report_and_route_nets(store: Store) -> None:
    cairo, alex = _branches(store)
    _rule(store, cairo, alex)
    create_rule(
        store,
        actor=ACTOR,
        code="TP-REV",
        markup_bps=0,
        from_branch_id=alex,
        to_branch_id=cairo,
        service_kind="calibration",
        effective_on="2026-01-01",
    )
    _charge(store, cairo, alex, "TC-A", 20000, "2026-03-01")
    _charge(store, cairo, alex, "TC-B", 8000, "2026-03-05")
    _charge(store, alex, cairo, "TC-C", 10000, "2026-03-07")
    outside = _charge(store, cairo, alex, "TC-OLD", 4000, "2026-01-15")
    settle_charge(store, actor="bob", charge_id=outside, on="2026-01-20")
    lines = settlement_report(store, starts_on="2026-03-01", ends_on="2026-03-31")
    by_route = {(line.from_branch_code, line.to_branch_code): line for line in lines}
    assert by_route[("CAI-1", "ALX-1")].charges == 2
    assert by_route[("CAI-1", "ALX-1")].outstanding_cents == 23000 + 9500
    assert by_route[("ALX-1", "CAI-1")].outstanding_cents == 10000
    nets = route_nets(store, starts_on="2026-03-01", ends_on="2026-03-31")
    assert len(nets) == 1
    assert nets[0].net_payer_code == "ALX-1"
    assert nets[0].net_cents == 22500
    with pytest.raises(ValidationError, match="ends_on"):
        settlement_report(store, starts_on="2026-04-01", ends_on="2026-03-01")


def test_deactivated_rule_stops_new_charges(store: Store) -> None:
    cairo, alex = _branches(store)
    rule_id = _rule(store, cairo, alex)
    retired = deactivate_rule(store, actor=ACTOR, rule_id=rule_id)
    assert retired.active is False
    with pytest.raises(BlockedError, match="no transfer price rule"):
        _charge(store, cairo, alex, "TC-LATE", 1000, "2026-03-01")
    with pytest.raises(ConflictError, match="already inactive"):
        deactivate_rule(store, actor=ACTOR, rule_id=rule_id)
