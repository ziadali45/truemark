"""Covered instruments and lifecycle transitions for contracts."""

from truemark import records
from truemark.contracts import (
    TRANSITIONS,
    ContractItem,
    ContractStatus,
    ServiceContract,
    get_contract,
)
from truemark.dates import parse_date
from truemark.errors import BlockedError, ConflictError, ValidationError
from truemark.instruments import get_instrument
from truemark.procedures import get_procedure
from truemark.records import audit_change
from truemark.store import Store

ITEM_COLUMNS = (
    "id, contract_id, instrument_id, procedure_id, interval_months,"
    " price_cents, next_due_on, last_job_id"
)


def list_items(store: Store, contract_id: int) -> list[ContractItem]:
    get_contract(store, contract_id)
    return records.list_records(
        store,
        ContractItem,
        f"SELECT {ITEM_COLUMNS} FROM contract_items WHERE contract_id = ? ORDER BY next_due_on, id",
        (contract_id,),
    )


def add_item(
    store: Store,
    *,
    actor: str,
    contract_id: int,
    instrument_id: int,
    procedure_id: int | None = None,
    interval_months: int = 12,
    price_cents: int | None = None,
    next_due_on: str | None = None,
) -> ContractItem:
    contract = get_contract(store, contract_id)
    if contract.status in (ContractStatus.EXPIRED, ContractStatus.CANCELLED):
        raise BlockedError(f"contract {contract.code} is {contract.status.value}")
    instrument = get_instrument(store, instrument_id)
    if instrument.customer_id != contract.customer_id:
        raise BlockedError("instrument does not belong to the contract customer")
    if not 1 <= interval_months <= 60:
        raise ValidationError("interval_months must be between 1 and 60")
    price = price_cents
    if procedure_id is not None:
        procedure = get_procedure(store, procedure_id)
        if not procedure.active:
            raise BlockedError(f"procedure {procedure.code} is inactive")
        if procedure.instrument_type != instrument.instrument_type:
            raise BlockedError("procedure instrument type does not match the instrument")
        if price is None:
            price = procedure.price_cents
    if price is None:
        price = 0
    if price < 0:
        raise ValidationError("price must not be negative")
    due = parse_date("next_due_on", next_due_on) if next_due_on else contract.starts_on
    with store.mutation(actor) as actor:
        existing = store.query_one(
            "SELECT id FROM contract_items WHERE contract_id = ? AND instrument_id = ?"
            " AND procedure_id IS ?",
            (contract_id, instrument_id, procedure_id),
        )
        if existing is not None:
            raise ConflictError("instrument is already covered under this procedure")
        item_id = records.insert_fields(
            store,
            "contract_items",
            {
                "contract_id": contract_id,
                "instrument_id": instrument_id,
                "procedure_id": procedure_id,
                "interval_months": interval_months,
                "price_cents": price,
                "next_due_on": due.isoformat(),
            },
        )
        audit_change(store, actor, "contract.add_item", "contract", contract_id, instrument.code)
    return records.get_record(
        store, ContractItem, "contract_items", ITEM_COLUMNS, item_id, "contract item"
    )


def transition_contract(
    store: Store, *, actor: str, contract_id: int, target: ContractStatus
) -> ServiceContract:
    contract = get_contract(store, contract_id)
    if target not in TRANSITIONS[contract.status]:
        raise BlockedError(
            f"contract {contract.code} cannot move {contract.status.value} -> {target.value}"
        )
    if target is ContractStatus.ACTIVE and not list_items(store, contract_id):
        raise BlockedError(f"contract {contract.code} has no covered instruments")
    with store.mutation(actor) as actor:
        store.execute(
            "UPDATE service_contracts SET status = ? WHERE id = ?", (target.value, contract_id)
        )
        audit_change(
            store,
            actor,
            "contract.transition",
            "contract",
            contract_id,
            f"{contract.status.value} -> {target.value}",
        )
    return get_contract(store, contract_id)
