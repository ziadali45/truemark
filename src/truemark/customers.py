"""Customer accounts that own instruments and receive invoices."""

from truemark.errors import ValidationError
from truemark.records import (
    audit_created,
    ensure_unique_code,
    flip_active,
    get_by_code,
    get_record,
    list_records,
)
from truemark.specs import Customer
from truemark.store import Store
from truemark.validation import optional_email, page_clause, require_code, require_text

_COLUMNS = "id, code, name, email, active, address"


def create_customer(
    store: Store,
    *,
    actor: str,
    code: str,
    name: str,
    email: str | None = None,
    address: str = "",
) -> Customer:
    code = require_code("code", code)
    name = require_text("name", name)
    email = optional_email(email)
    address = address.strip()
    if len(address) > 500:
        raise ValidationError("address must be at most 500 characters")
    with store.mutation(actor) as actor:
        ensure_unique_code(store, "customers", code, "customer")
        customer_id = store.insert(
            "INSERT INTO customers (code, name, email, address) VALUES (?, ?, ?, ?)",
            (code, name, email, address),
        )
        audit_created(store, actor=actor, entity_type="customer", entity_id=customer_id, code=code)
    return get_customer(store, customer_id)


def get_customer(store: Store, customer_id: int) -> Customer:
    return get_record(store, Customer, "customers", _COLUMNS, customer_id, "customer")


def get_customer_by_code(store: Store, code: str) -> Customer:
    return get_by_code(store, Customer, "customers", _COLUMNS, code, "customer")


def list_customers(
    store: Store, *, active_only: bool = False, limit: int | None = None, offset: int = 0
) -> list[Customer]:
    clause, page_params = page_clause(limit, offset)
    return list_records(
        store,
        Customer,
        f"SELECT {_COLUMNS} FROM customers WHERE (? = 0 OR active = 1) ORDER BY code{clause}",
        (1 if active_only else 0, *page_params),
    )


def set_customer_active(store: Store, *, actor: str, customer_id: int, active: bool) -> Customer:
    with store.mutation(actor) as actor:
        customer = get_customer(store, customer_id)
        flip_active(
            store,
            actor=actor,
            table="customers",
            entity_type="customer",
            entity_id=customer_id,
            code=customer.code,
            current=customer.active,
            active=active,
            action="customer.activate" if active else "customer.deactivate",
        )
    return get_customer(store, customer_id)
