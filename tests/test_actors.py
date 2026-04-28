"""Actor registry, enforcement and segregation setting."""

from pathlib import Path

import pytest

from helpers import ACTOR, cli_json, make_customer
from helpers import run_cli as run
from test_cli_billing import cli_json_error
from truemark import actors, actors_policy
from truemark.certificates import issue_certificate
from truemark.customers import create_customer
from truemark.errors import BlockedError, ConflictError, ValidationError
from truemark.specs import CalibrationJob
from truemark.store import Store, actor_check_registered, register_actor_check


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


def test_mutation_actor_check_is_a_registered_callback(store: Store) -> None:
    # Importing the actors module registered its check with the store;
    # the persistence layer itself holds no registry query.
    assert actor_check_registered()
    actors.check_mutation_actor(store, "anyone")  # empty registry: legacy mode
    bootstrap(store)
    actors.check_mutation_actor(store, ACTOR)
    with pytest.raises(BlockedError, match="not registered"):
        actors.check_mutation_actor(store, "mallory")
    # Even with the callback cleared (a caller who never imported the
    # actors module), the first mutation reloads and re-registers it,
    # so enforcement cannot be skipped by import order.
    previous = register_actor_check(None)
    try:
        assert not actor_check_registered()
        with pytest.raises(BlockedError, match="not registered"):
            create_customer(store, actor="mallory", code="CUST-7", name="Mallory")
        assert actor_check_registered()
    finally:
        if not actor_check_registered():
            register_actor_check(previous)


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


def test_certificate_issuer_role_and_segregation(
    store: Store, completed_job: CalibrationJob
) -> None:
    job = completed_job
    bootstrap(store)
    actors.register_actor(store, actor=ACTOR, code="bob", name="Bob", role="technician")
    actors.register_actor(store, actor=ACTOR, code="TECH-JOB-1", name="Sam", role="reviewer")
    with pytest.raises(BlockedError):
        issue_certificate(
            store, actor="bob", job_id=job.id, number="CERT-1", issued_on="2026-12-11"
        )
    actors_policy.set_segregation(store, actor=ACTOR, enabled=True)
    with pytest.raises(BlockedError):
        issue_certificate(
            store, actor="TECH-JOB-1", job_id=job.id, number="CERT-1", issued_on="2026-12-11"
        )
    certificate = issue_certificate(
        store, actor=ACTOR, job_id=job.id, number="CERT-1", issued_on="2026-12-11"
    )
    assert certificate.issued_by == ACTOR


def test_audit_queries_filter_and_page(store: Store) -> None:
    make_customer(store, code="CUST-1")
    make_customer(store, code="CUST-2")
    bootstrap(store)
    by_actor = store.list_audit(actor=ACTOR)
    assert by_actor
    assert all(entry.actor == ACTOR for entry in by_actor)
    creates = store.list_audit(action="customer.create")
    assert len(creates) == 2
    page_one = store.list_audit(limit=1, offset=0)
    page_two = store.list_audit(limit=1, offset=1)
    assert page_one[0].id != page_two[0].id
    assert store.list_audit(since="2999-01-01") == []
    assert store.list_audit(until="2000-01-01") == []
    today = by_actor[0].created_at[:10]
    assert store.list_audit(since=today, until=today)


def test_actor_cli(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = lab_db
    registered = cli_json(
        db,
        capsys,
        "actor",
        "register",
        "--actor",
        "alice",
        "--code",
        "alice",
        "--name",
        "Alice",
        "--role",
        "admin",
    )
    assert registered["role"] == "admin"
    stranger = run(
        db,
        "customer",
        "create",
        "--actor",
        "mallory",
        "--code",
        "CUST-9",
        "--name",
        "Mallory",
        "--json",
    )
    assert stranger == 1
    assert cli_json_error(capsys) == "blocked"
    segregation = cli_json(db, capsys, "actor", "segregation", "--actor", "alice", "--state", "on")
    assert segregation["segregation_of_duties"] is True
    assert run(db, "actor", "list") == 0
    assert "alice" in capsys.readouterr().out
    entries = cli_json(db, capsys, "audit", "--by", "alice", "--action", "settings.segregation")
    assert len(entries) == 1
    assert entries[0]["actor"] == "alice"
