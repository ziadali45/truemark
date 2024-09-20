"""Shared seeding through domain creators, never raw inserts."""

from truemark.customers import create_customer
from truemark.specs import Customer, ReferenceStandard, Technician
from truemark.standards import create_standard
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


def make_standard(
    store: Store, code: str = "STD-1", expires: str = "2027-06-30"
) -> ReferenceStandard:
    return create_standard(
        store,
        actor=ACTOR,
        code=code,
        name="Gauge block set",
        serial="GB-100",
        traceability_ref="NMI-CERT-2026-441",
        calibrated_on="2026-07-01",
        expires_on=expires,
        uncertainty="0.002",
        unit="mm",
    )
