"""Contract analytics: pipeline, concentration, load, dormancy."""

import pytest

from helpers import ACTOR, make_customer, make_instrument
from truemark.contracts import ContractStatus, create_contract
from truemark.contracts_analytics import (
    customer_concentration,
    dormant_contracts,
    due_load,
    interval_mix,
    renewal_pipeline,
)
from truemark.contracts_items import add_item, transition_contract
from truemark.errors import ValidationError
from truemark.store import Store


def live_contract(
    store: Store,
    customer_id: int,
    code: str,
    *,
    ends_on: str = "2027-03-31",
    interval: int = 6,
    price: int = 9000,
    next_due: str = "2026-07-01",
    instrument_code: str = "CAL-1",
) -> int:
    instrument = make_instrument(store, customer_id, code=instrument_code)
    contract = create_contract(
        store,
        actor=ACTOR,
        code=code,
        customer_id=customer_id,
        title="Cover",
        starts_on="2026-01-01",
        ends_on=ends_on,
    )
    add_item(
        store,
        actor=ACTOR,
        contract_id=contract.id,
        instrument_id=instrument.id,
        interval_months=interval,
        price_cents=price,
        next_due_on=next_due,
    )
    transition_contract(store, actor=ACTOR, contract_id=contract.id, target=ContractStatus.ACTIVE)
    return contract.id


def test_renewal_pipeline_and_concentration(store: Store) -> None:
    customer = make_customer(store)
    live_contract(store, customer.id, "CON-SOON")
    live_contract(
        store,
        customer.id,
        "CON-FAR",
        ends_on="2029-12-31",
        instrument_code="CAL-2",
    )
    pipeline = renewal_pipeline(store, as_of="2027-01-01")
    assert [row.code for row in pipeline] == ["CON-SOON"]
    assert pipeline[0].annual_value_cents == 18000
    assert pipeline[0].verdict == "renewal talk overdue"
    with pytest.raises(ValidationError):
        renewal_pipeline(store, as_of="2027-01-01", within_days=10)
    concentration = customer_concentration(store)
    assert concentration[0].live_contracts == 2
    assert concentration[0].share_pct == 100.0
    assert concentration[0].verdict == "a third of the book"


def test_interval_mix_due_load_and_dormancy(store: Store) -> None:
    customer = make_customer(store)
    live_contract(store, customer.id, "CON-1", interval=6, next_due="2026-06-15")
    live_contract(
        store,
        customer.id,
        "CON-2",
        interval=12,
        price=12000,
        next_due="2026-08-01",
        instrument_code="CAL-2",
    )
    mix = {row.interval_months: row for row in interval_mix(store)}
    assert mix[6].annual_value_cents == 18000
    assert mix[12].verdict == "the standard year"
    load = due_load(store, as_of="2026-07-01", months=3)
    assert load[0].month == "2026-07"
    assert load[0].overdue_items == 1
    assert load[0].verdict == "carries overdue visits"
    assert load[1].items_due == 1
    dormant = dormant_contracts(store, as_of="2026-07-01")
    assert dormant[0].code == "CON-1"
    assert dormant[0].verdict == "sold but never visited"


def test_pipeline_interval_load_branches(store: Store) -> None:
    customer = make_customer(store)
    live_contract(store, customer.id, "CON-PAST", ends_on="2026-12-31")
    live_contract(
        store,
        customer.id,
        "CON-PLAN",
        ends_on="2027-06-30",
        interval=24,
        next_due="2027-05-01",
        instrument_code="CAL-2",
    )
    pipeline = {row.code: row for row in renewal_pipeline(store, as_of="2027-01-15")}
    assert pipeline["CON-PAST"].verdict == "past end, still live"
    assert pipeline["CON-PLAN"].verdict == "plan the renewal"
    mix = {row.interval_months: row for row in interval_mix(store)}
    assert mix[24].verdict == "assurance stretched thin"
    load = due_load(store, as_of="2027-01-15", months=3)
    assert load[1].verdict == "quiet month"
    dormant = {row.code: row for row in dormant_contracts(store, as_of="2027-01-15")}
    assert dormant["CON-PLAN"].verdict == "not yet due"
    concentration = customer_concentration(store)
    assert concentration[0].verdict == "a third of the book"


def test_short_cycle_and_slipping_visits(store: Store) -> None:
    customer = make_customer(store)
    live_contract(
        store,
        customer.id,
        "CON-SHORT",
        interval=3,
        next_due="2026-01-01",
        ends_on="2027-12-31",
    )
    mix = {row.interval_months: row for row in interval_mix(store)}
    assert mix[3].verdict == "bench load is mostly short-cycle"
    dormant = {row.code: row for row in dormant_contracts(store, as_of="2026-06-01")}
    assert dormant["CON-SHORT"].verdict == "sold but never visited"
    load = due_load(store, as_of="2026-06-01", months=2)
    assert load[0].verdict == "carries overdue visits"


def test_suspended_expiring_and_standard_year(store: Store) -> None:
    customer = make_customer(store)
    contract_id = live_contract(store, customer.id, "CON-SUSP", interval=12, ends_on="2027-06-30")
    transition_contract(
        store, actor=ACTOR, contract_id=contract_id, target=ContractStatus.SUSPENDED
    )
    pipeline = {row.code: row for row in renewal_pipeline(store, as_of="2027-01-01")}
    assert pipeline["CON-SUSP"].verdict == "suspended and expiring"
    mix = {row.interval_months: row for row in interval_mix(store)}
    assert mix[12].verdict == "the standard year"
    concentration = customer_concentration(store)
    assert concentration[0].verdict == "a third of the book"


def test_material_concentration(store: Store) -> None:
    first = make_customer(store)
    second = make_customer(store, code="BETA")
    third = make_customer(store, code="GAMMA")
    live_contract(store, first.id, "CON-A", price=4000, instrument_code="CAL-A")
    live_contract(store, second.id, "CON-B", price=3000, instrument_code="CAL-B")
    live_contract(store, third.id, "CON-C", price=3000, instrument_code="CAL-C")
    rows = {row.customer_id: row for row in customer_concentration(store)}
    assert rows[first.id].verdict == "a third of the book"
    assert rows[second.id].verdict == "material concentration"
