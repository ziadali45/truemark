"""Shared seeding through domain creators, never raw inserts."""

from truemark.customers import create_customer
from truemark.specs import Customer
from truemark.store import Store

ACTOR = "alice"


def make_store() -> Store:
    return Store.open(":memory:")


def make_customer(store: Store, code: str = "ACME") -> Customer:
    return create_customer(
        store, actor=ACTOR, code=code, name=f"{code} Manufacturing", email="lab@example.com"
    )
