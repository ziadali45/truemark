"""Customer accounts that own instruments and receive invoices."""

import sqlite3

from truemark.errors import ConflictError, NotFoundError
from truemark.specs import Customer
from truemark.store import Store
from truemark.validation import optional_email, require_actor, require_code, require_text


def _from_row(row: sqlite3.Row) -> Customer:
    return Customer(
        id=int(row["id"]),
        code=str(row["code"]),
        name=str(row["name"]),
        email=str(row["email"]),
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
        existing = store.query_one("SELECT id FROM customers WHERE code = ?", (code,))
        if existing is not None:
            raise ConflictError(f"customer code already exists: {code}")
        customer_id = store.insert(
            "INSERT INTO customers (code, name, email) VALUES (?, ?, ?)", (code, name, email)
        )
        store.audit(
            actor=actor,
            action="customer.create",
            entity_type="customer",
            entity_id=customer_id,
            detail=code,
        )
    return get_customer(store, customer_id)


def get_customer(store: Store, customer_id: int) -> Customer:
    row = store.query_one(
        "SELECT id, code, name, email, active FROM customers WHERE id = ?", (customer_id,)
    )
    if row is None:
        raise NotFoundError(f"customer not found: {customer_id}")
    return _from_row(row)


def get_customer_by_code(store: Store, code: str) -> Customer:
    row = store.query_one(
        "SELECT id, code, name, email, active FROM customers WHERE code = ?", (code.strip(),)
    )
    if row is None:
        raise NotFoundError(f"customer not found: {code}")
    return _from_row(row)


def list_customers(store: Store, *, active_only: bool = False) -> list[Customer]:
    rows = store.query_all(
        """
        SELECT id, code, name, email, active FROM customers
        WHERE (? = 0 OR active = 1)
        ORDER BY code
        """,
        (1 if active_only else 0,),
    )
    return [_from_row(row) for row in rows]


def set_customer_active(store: Store, *, actor: str, customer_id: int, active: bool) -> Customer:
    actor = require_actor(actor)
    with store.transaction():
        customer = get_customer(store, customer_id)
        if customer.active == active:
            raise ConflictError(
                f"customer {customer.code} is already {'active' if active else 'inactive'}"
            )
        store.execute(
            "UPDATE customers SET active = ? WHERE id = ?", (1 if active else 0, customer_id)
        )
        store.audit(
            actor=actor,
            action="customer.activate" if active else "customer.deactivate",
            entity_type="customer",
            entity_id=customer_id,
            detail=customer.code,
        )
    return get_customer(store, customer_id)
