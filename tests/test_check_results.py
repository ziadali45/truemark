"""Check results: computed outcome, quarantine, second-person release.

The quarantine tests go through job creation and asset transitions
rather than only the register, because the register alone would
not prove that quarantined equipment is actually refused work.
Boundary behaviour matters here: a deviation exactly on the
acceptance limit passes, and one step beyond it quarantines.
"""

from datetime import date
from decimal import Decimal

import pytest

from helpers import ACTOR, make_instrument, make_standard, make_technician
from truemark.assets import acquire_asset
from truemark.assets_lifecycle import transition_asset
from truemark.check_plans import create_plan, set_plan_active
from truemark.check_results import (
    is_quarantined,
    last_pass_on,
    list_quarantines,
    list_results,
    open_quarantine,
    record_result,
)
from truemark.errors import BlockedError, ConflictError, ValidationError
from truemark.jobs import create_job
from truemark.specs import Customer
from truemark.standards import require_usable_standard
from truemark.store import Store


def _standard_plan(store: Store) -> int:
    standard = make_standard(store)
    plan = create_plan(
        store,
        actor=ACTOR,
        code="CHK-GB",
        interval_days=30,
        acceptance_limit="0.01",
        unit="mm",
        method="25 mm block",
        starts_on="2026-12-01",
        standard_id=standard.id,
    )
    return plan.id


def _record(
    store: Store, plan_id: int, on: str, measured: str, actor: str = ACTOR, expected: str = "25"
) -> object:
    return record_result(
        store, actor=actor, plan_id=plan_id, performed_on=on, measured=measured, expected=expected
    )


def test_pass_on_the_limit_and_deviation_sign(store: Store) -> None:
    plan_id = _standard_plan(store)
    outcome = _record(store, plan_id, "2026-12-02", "24.99")
    assert outcome.result.outcome == "pass"  # type: ignore[attr-defined]
    assert outcome.result.deviation == Decimal("-0.01")  # type: ignore[attr-defined]
    assert not outcome.quarantined and not outcome.released  # type: ignore[attr-defined]
    assert outcome.quarantine_id is None  # type: ignore[attr-defined]
    assert last_pass_on(store, plan_id) == date(2026, 12, 2)
    assert [row.outcome for row in list_results(store, plan_id, outcome="pass")] == ["pass"]
    assert list_results(store, plan_id, outcome="fail") == []


def test_failure_quarantines_and_blocks_standard(store: Store, customer: Customer) -> None:
    plan_id = _standard_plan(store)  # STD-1 checked against the 25 mm block
    outcome = _record(store, plan_id, "2026-12-02", "25.02")
    assert outcome.result.outcome == "fail" and outcome.quarantined  # type: ignore[attr-defined]
    assert is_quarantined(store, standard_id=1)
    register = list_quarantines(store, status="open")
    assert len(register) == 1 and register[0].opened_by == ACTOR
    with pytest.raises(BlockedError, match="quarantined"):
        require_usable_standard(store, 1, on=date(2026, 12, 3))
    instrument = make_instrument(store, customer.id)
    technician = make_technician(store)
    with pytest.raises(BlockedError, match="quarantined"):
        create_job(
            store,
            actor=ACTOR,
            code="JOB-Q",
            instrument_id=instrument.id,
            received_on="2026-12-03",
            technician_id=technician.id,
            standard_id=1,
        )


def test_second_failure_reuses_open_quarantine(store: Store) -> None:
    plan_id = _standard_plan(store)
    first = _record(store, plan_id, "2026-12-02", "25.02")
    second = _record(store, plan_id, "2026-12-03", "25.05", actor="bob")
    assert second.quarantine_id == first.quarantine_id  # type: ignore[attr-defined]
    assert len(list_quarantines(store)) == 1
    assert last_pass_on(store, plan_id) is None


def test_same_person_pass_does_not_release(store: Store) -> None:
    plan_id = _standard_plan(store)
    _record(store, plan_id, "2026-12-02", "25.02")
    outcome = _record(store, plan_id, "2026-12-03", "25.001")
    assert outcome.result.outcome == "pass" and outcome.quarantined  # type: ignore[attr-defined]
    assert not outcome.released and is_quarantined(store, standard_id=1)  # type: ignore[attr-defined]


def test_second_person_pass_releases(store: Store) -> None:
    plan_id = _standard_plan(store)
    _record(store, plan_id, "2026-12-02", "25.02")
    outcome = _record(store, plan_id, "2026-12-04", "25.001", actor="bob")
    assert outcome.released and not outcome.quarantined  # type: ignore[attr-defined]
    released = list_quarantines(store, status="released")
    assert released[0].released_by == "bob" and released[0].released_on == date(2026, 12, 4)
    assert released[0].release_result_id == outcome.result.id  # type: ignore[attr-defined]
    assert open_quarantine(store, standard_id=1) is None
    assert require_usable_standard(store, 1, on=date(2026, 12, 5)).code == "STD-1"


def test_result_refusals(store: Store) -> None:
    plan_id = _standard_plan(store)
    with pytest.raises(ValidationError, match="before plan start"):
        _record(store, plan_id, "2026-11-30", "25")
    _record(store, plan_id, "2026-12-10", "25")
    with pytest.raises(ValidationError, match="predates latest"):
        _record(store, plan_id, "2026-12-09", "25")
    with pytest.raises(ValidationError):
        _record(store, plan_id, "2026-12-11", "not-a-number")
    set_plan_active(store, actor=ACTOR, plan_id=plan_id, active=False)
    with pytest.raises(ConflictError, match="retired"):
        _record(store, plan_id, "2026-12-11", "25")


def test_asset_quarantine_blocks_return_to_service(store: Store) -> None:
    asset = acquire_asset(
        store,
        actor=ACTOR,
        code="BAL-9",
        name="Analytical balance",
        category="mass",
        acquired_on="2025-11-17",
        cost_cents=145000,
        useful_life_months=96,
    )
    plan = create_plan(
        store,
        actor=ACTOR,
        code="CHK-BAL",
        interval_days=7,
        acceptance_limit="0.1",
        unit="g",
        method="100 g weight",
        starts_on="2026-12-01",
        asset_id=asset.id,
    )
    _record(store, plan.id, "2026-12-02", "100.4", expected="100")
    transition_asset(store, actor=ACTOR, asset_id=asset.id, target="maintenance", on="2026-12-03")
    with pytest.raises(ConflictError, match="quarantined"):
        transition_asset(
            store, actor=ACTOR, asset_id=asset.id, target="in_service", on="2026-12-04"
        )
    _record(store, plan.id, "2026-12-05", "100.02", actor="bob", expected="100")
    back = transition_asset(
        store, actor=ACTOR, asset_id=asset.id, target="in_service", on="2026-12-06"
    )
    assert back.status == "in_service" and not is_quarantined(store, asset_id=asset.id)
