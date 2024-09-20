import pytest

from helpers import ACTOR, make_customer, make_store
from truemark.customers import (
    create_customer,
    get_customer_by_code,
    list_customers,
    set_customer_active,
)
from truemark.errors import ConflictError, NotFoundError, ValidationError


def test_create_and_fetch_customer() -> None:
    store = make_store()
    customer = make_customer(store)
    assert customer.id == 1
    assert customer.code == "ACME"
    assert customer.active is True
    assert get_customer_by_code(store, "ACME") == customer
    audit = store.list_audit(entity_type="customer")
    assert audit[0].action == "customer.create"
    assert audit[0].actor == ACTOR


def test_duplicate_code_conflicts() -> None:
    store = make_store()
    make_customer(store)
    with pytest.raises(ConflictError) as excinfo:
        create_customer(store, actor=ACTOR, code="ACME", name="Other")
    assert excinfo.value.code == "conflict"
    assert excinfo.value.exit_code == 1


def test_invalid_customer_input_fails_loudly() -> None:
    store = make_store()
    with pytest.raises(ValidationError):
        create_customer(store, actor="", code="ACME", name="Acme")
    with pytest.raises(ValidationError):
        create_customer(store, actor=ACTOR, code="AC ME", name="Acme")
    with pytest.raises(ValidationError):
        create_customer(store, actor=ACTOR, code="ACME", name="Acme", email="nope")
    assert list_customers(store) == []


def test_deactivate_and_list_filter() -> None:
    store = make_store()
    acme = make_customer(store, "ACME")
    make_customer(store, "BETA")
    updated = set_customer_active(store, actor=ACTOR, customer_id=acme.id, active=False)
    assert updated.active is False
    assert [c.code for c in list_customers(store, active_only=True)] == ["BETA"]
    assert [c.code for c in list_customers(store)] == ["ACME", "BETA"]
    with pytest.raises(ConflictError):
        set_customer_active(store, actor=ACTOR, customer_id=acme.id, active=False)
    with pytest.raises(NotFoundError):
        set_customer_active(store, actor=ACTOR, customer_id=999, active=True)
