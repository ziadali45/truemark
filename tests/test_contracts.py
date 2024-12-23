"""Service contracts and periodic job generation."""

from datetime import date

import pytest

from helpers import ACTOR, make_customer, make_instrument
from truemark.contracts import ContractStatus, create_contract, list_contracts
from truemark.contracts_generate import (
    add_months,
    due_items,
    expire_contracts,
    generate_due_jobs,
)
from truemark.contracts_items import add_item, list_items, transition_contract
from truemark.errors import BlockedError
from truemark.jobs import get_job_by_code
from truemark.store import Store


def active_contract(store: Store) -> tuple[int, int]:
    customer = make_customer(store)
    instrument = make_instrument(store, customer.id)
    contract = create_contract(
        store,
        actor=ACTOR,
        code="CON-1",
        customer_id=customer.id,
        title="Annual cover",
        starts_on="2026-01-01",
        ends_on="2027-12-31",
    )
    add_item(
        store,
        actor=ACTOR,
        contract_id=contract.id,
        instrument_id=instrument.id,
        interval_months=6,
        price_cents=9000,
        next_due_on="2026-07-01",
    )
    transition_contract(store, actor=ACTOR, contract_id=contract.id, target=ContractStatus.ACTIVE)
    return contract.id, instrument.id


def test_contract_lifecycle_and_generation(store: Store) -> None:
    contract_id, _ = active_contract(store)
    assert [c.code for c in list_contracts(store, status="active")] == ["CON-1"]
    due = due_items(store, as_of="2026-07-15")
    assert len(due) == 1
    assert due[0].days_overdue == 14
    created = generate_due_jobs(store, actor=ACTOR, as_of="2026-07-15")
    assert created == ["CON-1-1-202607"]
    job = get_job_by_code(store, "CON-1-1-202607")
    assert job.price_cents == 9000
    item = list_items(store, contract_id)[0]
    assert item.next_due_on == date(2027, 1, 1)
    assert item.last_job_id == job.id
    assert generate_due_jobs(store, actor=ACTOR, as_of="2026-07-15") == []
    assert expire_contracts(store, actor=ACTOR, as_of="2028-01-15") == ["CON-1"]


def test_activation_requires_items(store: Store) -> None:
    customer = make_customer(store)
    contract = create_contract(
        store,
        actor=ACTOR,
        code="CON-2",
        customer_id=customer.id,
        title="Empty",
        starts_on="2026-01-01",
        ends_on="2026-12-31",
    )
    with pytest.raises(BlockedError):
        transition_contract(
            store, actor=ACTOR, contract_id=contract.id, target=ContractStatus.ACTIVE
        )


def test_add_months_clamps() -> None:
    assert add_months(date(2026, 1, 31), 1) == date(2026, 2, 28)
    assert add_months(date(2026, 12, 15), 6) == date(2027, 6, 15)
