"""Actor registry, enforcement and segregation setting."""

import pytest

from helpers import ACTOR, make_customer
from truemark import actors, actors_policy
from truemark.customers import create_customer
from truemark.errors import BlockedError, ConflictError, ValidationError
from truemark.store import Store


def bootstrap(store: Store) -> None:
    actors.register_actor(store, actor=ACTOR, code=ACTOR, name="Alice", role="admin")


def test_first_actor_must_be_admin(store: Store) -> None:
    with pytest.raises(ValidationError):
        actors.register_actor(store, actor=ACTOR, code=ACTOR, name="Alice", role="technician")
    bootstrap(store)
    assert actors.registry_active(store)
    assert actors.get_actor_by_code(store, ACTOR).role == "admin"


def test_unregistered_actor_blocked_once_registry_active(store: Store) -> None:
    make_customer(store)
    bootstrap(store)
    with pytest.raises(BlockedError):
        create_customer(store, actor="mallory", code="CUST-2", name="Mallory")
    customer = make_customer(store, code="CUST-2")
    assert customer.code == "CUST-2"


def test_only_admin_administers_actors(store: Store) -> None:
    bootstrap(store)
    actors.register_actor(store, actor=ACTOR, code="bob", name="Bob", role="technician")
    with pytest.raises(BlockedError):
        actors.register_actor(store, actor="bob", code="carol", name="Carol", role="reviewer")
    with pytest.raises(ConflictError):
        actors.register_actor(store, actor=ACTOR, code="bob", name="Bob Again", role="reviewer")


def test_deactivated_actor_blocked_and_last_admin_protected(store: Store) -> None:
    bootstrap(store)
    bob = actors.register_actor(store, actor=ACTOR, code="bob", name="Bob", role="technician")
    actors.set_actor_active(store, actor=ACTOR, actor_id=bob.id, active=False)
    with pytest.raises(BlockedError):
        create_customer(store, actor="bob", code="CUST-9", name="Bob Co")
    alice = actors.get_actor_by_code(store, ACTOR)
    with pytest.raises(ConflictError):
        actors.set_actor_active(store, actor=ACTOR, actor_id=alice.id, active=False)
    assert [a.code for a in actors.list_actors(store, active_only=True)] == [ACTOR]


def test_segregation_setting(store: Store) -> None:
    assert not actors_policy.segregation_enabled(store)
    bootstrap(store)
    actors.register_actor(store, actor=ACTOR, code="bob", name="Bob", role="technician")
    with pytest.raises(BlockedError):
        actors_policy.set_segregation(store, actor="bob", enabled=True)
    assert actors_policy.set_segregation(store, actor=ACTOR, enabled=True)
    assert actors_policy.segregation_enabled(store)
