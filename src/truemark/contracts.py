"""Service contracts: periodic calibration cover for a customer.

Covered items and transitions live in contracts_items; job
generation for due items lives in contracts_generate.
"""

from datetime import date
from enum import Enum
from typing import NamedTuple

from truemark import records
from truemark.customers import get_customer
from truemark.dates import parse_date
from truemark.errors import BlockedError, ValidationError
from truemark.records import audit_change, ensure_unique_code
from truemark.store import Store
from truemark.validation import require_code, require_text


class ContractStatus(str, Enum):
    DRAFT = "draft"
    ACTIVE = "active"
    SUSPENDED = "suspended"
    EXPIRED = "expired"
    CANCELLED = "cancelled"


TRANSITIONS: dict[ContractStatus, tuple[ContractStatus, ...]] = {
    ContractStatus.DRAFT: (ContractStatus.ACTIVE, ContractStatus.CANCELLED),
    ContractStatus.ACTIVE: (
        ContractStatus.SUSPENDED,
        ContractStatus.EXPIRED,
        ContractStatus.CANCELLED,
    ),
    ContractStatus.SUSPENDED: (
        ContractStatus.ACTIVE,
        ContractStatus.EXPIRED,
        ContractStatus.CANCELLED,
    ),
    ContractStatus.EXPIRED: (),
    ContractStatus.CANCELLED: (),
}


class ServiceContract(NamedTuple):
    id: int
    code: str
    customer_id: int
    title: str
    starts_on: date
    ends_on: date
    status: ContractStatus = ContractStatus.DRAFT
    notes: str = ""


class ContractItem(NamedTuple):
    id: int
    contract_id: int
    instrument_id: int
    procedure_id: int | None
    interval_months: int
    price_cents: int
    next_due_on: date
    last_job_id: int | None = None


_COLUMNS = "id, code, customer_id, title, starts_on, ends_on, status, notes"


def parse_status(value: str) -> ContractStatus:
    try:
        return ContractStatus(value.strip().lower())
    except ValueError:
        choices = ", ".join(status.value for status in ContractStatus)
        raise ValidationError(f"status must be one of {choices}, got {value!r}") from None


def create_contract(
    store: Store,
    *,
    actor: str,
    code: str,
    customer_id: int,
    title: str,
    starts_on: str,
    ends_on: str,
    notes: str = "",
) -> ServiceContract:
    cleaned = require_code("code", code)
    starts = parse_date("starts_on", starts_on)
    ends = parse_date("ends_on", ends_on)
    if ends < starts:
        raise ValidationError("ends_on must not be before starts_on")
    customer = get_customer(store, customer_id)
    if not customer.active:
        raise BlockedError(f"customer {customer.code} is inactive")
    with store.mutation(actor) as actor:
        ensure_unique_code(store, "service_contracts", cleaned, "service contract")
        if len(notes.strip()) > 500:
            raise ValidationError("notes must be at most 500 characters")
        contract_id = store.insert(
            "INSERT INTO service_contracts"
            " (code, customer_id, title, starts_on, ends_on, notes)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (
                cleaned,
                customer_id,
                require_text("title", title),
                starts.isoformat(),
                ends.isoformat(),
                notes.strip(),
            ),
        )
        audit_change(store, actor, "contract.create", "contract", contract_id, cleaned)
    return get_contract(store, contract_id)


def get_contract(store: Store, contract_id: int) -> ServiceContract:
    return records.get_record(
        store, ServiceContract, "service_contracts", _COLUMNS, contract_id, "service contract"
    )


def get_contract_by_code(store: Store, code: str) -> ServiceContract:
    return records.get_by_code(
        store, ServiceContract, "service_contracts", _COLUMNS, code, "service contract"
    )


def list_contracts(
    store: Store, *, customer_id: int | None = None, status: str | None = None
) -> list[ServiceContract]:
    clauses: list[str] = []
    params: list[object] = []
    if customer_id is not None:
        get_customer(store, customer_id)
        clauses.append("customer_id = ?")
        params.append(customer_id)
    if status is not None:
        clauses.append("status = ?")
        params.append(parse_status(status).value)
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    return records.list_records(
        store,
        ServiceContract,
        f"SELECT {_COLUMNS} FROM service_contracts{where} ORDER BY code",
        tuple(params),
    )
