"""Customer accounts that own instruments and receive invoices."""

import sqlite3

from truemark.records import (
    audit_created,
    ensure_unique_code,
    flip_active,
    require_row,
    row_int,
    row_text,
)
from truemark.specs import Customer
from truemark.store import Store
from truemark.validation import (
    optional_email,
    page_clause,
    require_actor,
    require_code,
    require_text,
)

_COLUMNS = "id, code, name, email, active"


def _from_row(row: sqlite3.Row) -> Customer:
    return Customer(
        id=row_int(row, "id"),
        code=row_text(row, "code"),
        name=row_text(row, "name"),
        email=row_text(row, "email"),
        active=bool(row["active"]),
    )


def create_customer(
    store: Store, *, actor: str, code: str, name: str, email: str | None = None
) -> Customer:
    actor = require_actor(actor)
    code = require_code("code", code)
    name = require_text("name", name)
    email = optional_email(email)
    with store.transaction():
        ensure_unique_code(store, "customers", code, "customer")
        customer_id = store.insert(
            "INSERT INTO customers (code, name, email) VALUES (?, ?, ?)", (code, name, email)
        )
        audit_created(store, actor=actor, entity_type="customer", entity_id=customer_id, code=code)
    return get_customer(store, customer_id)


def get_customer(store: Store, customer_id: int) -> Customer:
    row = require_row(
        store,
        f"SELECT {_COLUMNS} FROM customers WHERE id = ?",
        (customer_id,),
        f"customer not found: {customer_id}",
    )
    return _from_row(row)


def get_customer_by_code(store: Store, code: str) -> Customer:
    row = require_row(
        store,
        f"SELECT {_COLUMNS} FROM customers WHERE code = ?",
        (code.strip(),),
        f"customer not found: {code}",
    )
    return _from_row(row)


def list_customers(
    store: Store, *, active_only: bool = False, limit: int | None = None, offset: int = 0
) -> list[Customer]:
    clause, page_params = page_clause(limit, offset)
    rows = store.query_all(
        f"SELECT {_COLUMNS} FROM customers WHERE (? = 0 OR active = 1) ORDER BY code{clause}",
        (1 if active_only else 0, *page_params),
    )
    return [_from_row(row) for row in rows]


def set_customer_active(store: Store, *, actor: str, customer_id: int, active: bool) -> Customer:
    actor = require_actor(actor)
    with store.transaction():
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
