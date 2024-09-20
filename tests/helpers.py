"""Shared seeding through domain creators, never raw inserts."""

from truemark.customers import create_customer
from truemark.specs import Customer, Technician
from truemark.store import Store
from truemark.technicians import create_technician

ACTOR = "alice"


def make_store() -> Store:
    return Store.open(":memory:")


def make_customer(store: Store, code: str = "ACME") -> Customer:
    return create_customer(
        store, actor=ACTOR, code=code, name=f"{code} Manufacturing", email="lab@example.com"
    )


def make_technician(store: Store, code: str = "T01", level: int = 3) -> Technician:
    return create_technician(
        store, actor=ACTOR, code=code, name="Sam Rivera", competency_level=level
    )
