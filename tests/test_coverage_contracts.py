"""Contract item guards and contract CLI coverage."""

from pathlib import Path

import pytest

from helpers import ACTOR, captured_json, make_customer, make_instrument, run_cli
from test_procedures import make_procedure
from truemark.contracts import (
    ContractStatus,
    create_contract,
    get_contract_by_code,
    list_contracts,
    parse_status,
)
from truemark.contracts_items import add_item, transition_contract
from truemark.customers import set_customer_active
from truemark.errors import BlockedError, ConflictError, ValidationError
from truemark.procedures import set_procedure_active, set_procedure_price
from truemark.store import Store


def draft_contract(store: Store, code: str = "CON-C1") -> tuple[int, int, int]:
    customer = make_customer(store, code=f"CUST-{code}")
    instrument = make_instrument(store, customer.id, code=f"INST-{code}")
    contract = create_contract(
        store,
        actor=ACTOR,
        code=code,
        customer_id=customer.id,
        title="cover",
        starts_on="2026-01-01",
        ends_on="2026-12-31",
    )
    return contract.id, customer.id, instrument.id


def test_add_item_guards(store: Store) -> None:
    contract_id, _customer_id, instrument_id = draft_contract(store)
    other = make_customer(store, code="CUST-OTHER")
    foreign = make_instrument(store, other.id, code="INST-FOREIGN")
    base = {"actor": ACTOR, "contract_id": contract_id}
    with pytest.raises(BlockedError):
        add_item(store, instrument_id=foreign.id, **base)
    with pytest.raises(ValidationError):
        add_item(store, instrument_id=instrument_id, interval_months=0, **base)
    with pytest.raises(ValidationError):
        add_item(store, instrument_id=instrument_id, price_cents=-1, **base)
    procedure = make_procedure(store)
    set_procedure_price(store, actor=ACTOR, procedure_id=procedure.id, price_cents=7500)
    item = add_item(store, instrument_id=instrument_id, procedure_id=procedure.id, **base)
    assert item.price_cents == 7500
    with pytest.raises(ConflictError):
        add_item(store, instrument_id=instrument_id, procedure_id=procedure.id, **base)
    mismatch = make_procedure(store, code="PROC-MIC")
    store.execute(
        "UPDATE procedures SET instrument_type = 'micrometer' WHERE id = ?", (mismatch.id,)
    )
    with pytest.raises(BlockedError):
        add_item(store, instrument_id=instrument_id, procedure_id=mismatch.id, **base)
    set_procedure_active(store, actor=ACTOR, procedure_id=mismatch.id, active=False)
    with pytest.raises(BlockedError):
        add_item(store, instrument_id=instrument_id, procedure_id=mismatch.id, **base)
    with pytest.raises(BlockedError):
        transition_contract(
            store, actor=ACTOR, contract_id=contract_id, target=ContractStatus.SUSPENDED
        )
    transition_contract(store, actor=ACTOR, contract_id=contract_id, target=ContractStatus.ACTIVE)
    transition_contract(
        store, actor=ACTOR, contract_id=contract_id, target=ContractStatus.CANCELLED
    )
    with pytest.raises(BlockedError):
        add_item(store, instrument_id=instrument_id, **base)


def test_contract_create_guards(store: Store) -> None:
    contract_id, customer_id, _instrument_id = draft_contract(store, code="CON-C2")
    assert get_contract_by_code(store, "CON-C2").id == contract_id
    assert [c.code for c in list_contracts(store, customer_id=customer_id)] == ["CON-C2"]
    with pytest.raises(ValidationError):
        parse_status("bogus")
    base = {"actor": ACTOR, "customer_id": customer_id, "title": "x"}
    with pytest.raises(ValidationError):
        create_contract(store, code="CON-C3", starts_on="2026-12-31", ends_on="2026-01-01", **base)
    with pytest.raises(ValidationError):
        create_contract(
            store,
            code="CON-C4",
            starts_on="2026-01-01",
            ends_on="2026-12-31",
            notes="x" * 501,
            **base,
        )
    set_customer_active(store, actor=ACTOR, customer_id=customer_id, active=False)
    with pytest.raises(BlockedError):
        create_contract(store, code="CON-C5", starts_on="2026-01-01", ends_on="2026-12-31", **base)


def test_contract_cli_show(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = tmp_path / "lab.db"
    assert run_cli(db, "init") == 0
    capsys.readouterr()
    assert (
        run_cli(
            db, "customer", "create", "--actor", ACTOR, "--code", "C1", "--name", "Acme", "--json"
        )
        == 0
    )
    capsys.readouterr()
    args = (
        "contract",
        "create",
        "--actor",
        ACTOR,
        "--code",
        "CON-CLI",
        "--customer",
        "1",
        "--title",
        "cover",
        "--starts-on",
        "2026-01-01",
        "--ends-on",
        "2026-12-31",
        "--json",
    )
    assert run_cli(db, *args) == 0
    assert captured_json(capsys)["code"] == "CON-CLI"
    assert run_cli(db, "contract", "show", "1", "--json") == 0
    payload = captured_json(capsys)
    assert payload["customer_code"] == "C1"
    assert payload["item_count"] == 0
    assert payload["annual_value_cents"] == 0
