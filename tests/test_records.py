import pytest

from helpers import make_customer
from truemark.errors import ConflictError, NotFoundError, ValidationError
from truemark.records import ensure_unique_code, flip_active, require_row
from truemark.store import Store


def test_require_row_and_unique_code() -> None:
    with Store.open(":memory:") as store:
        customer = make_customer(store)
        row = require_row(
            store, "SELECT code FROM customers WHERE id = ?", (customer.id,), "missing"
        )
        assert row["code"] == "ACME"
        with pytest.raises(NotFoundError, match="missing"):
            require_row(store, "SELECT code FROM customers WHERE id = ?", (99,), "missing")
        with pytest.raises(ConflictError, match="customer code already exists"):
            ensure_unique_code(store, "customers", "ACME", "customer")
        ensure_unique_code(store, "customers", "BETA", "customer")
        with pytest.raises(ValidationError, match="unknown table"):
            ensure_unique_code(store, "customers; DROP TABLE customers", "X", "customer")


def test_flip_active_refuses_noop_and_audits() -> None:
    with Store.open(":memory:") as store:
        customer = make_customer(store)
        with store.transaction():
            with pytest.raises(ConflictError, match="already active"):
                flip_active(
                    store,
                    actor="alice",
                    table="customers",
                    entity_type="customer",
                    entity_id=customer.id,
                    code=customer.code,
                    current=True,
                    active=True,
                    action="customer.activate",
                )
            flip_active(
                store,
                actor="alice",
                table="customers",
                entity_type="customer",
                entity_id=customer.id,
                code=customer.code,
                current=True,
                active=False,
                action="customer.deactivate",
            )
        actions = [entry.action for entry in store.list_audit(entity_type="customer")]
    assert "customer.deactivate" in actions
