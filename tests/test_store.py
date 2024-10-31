import os
import stat
from pathlib import Path

import pytest

from truemark.errors import ConflictError, DatabaseError, ValidationError
from truemark.schema import MIGRATIONS, check_contiguous
from truemark.store import Store, migration_statements


def test_open_missing_database_refuses(tmp_path: Path) -> None:
    with pytest.raises(DatabaseError, match="does not exist"):
        Store.open(tmp_path / "lab.db")


def test_created_database_is_0600_and_migrated(tmp_path: Path) -> None:
    path = tmp_path / "lab.db"
    with Store.open(path, create=True) as store:
        assert store.schema_version() == len(MIGRATIONS)
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600
    # Reopening does not re-apply migrations.
    with Store.open(path) as store:
        assert store.schema_version() == len(MIGRATIONS)


def test_migration_statements_keep_semicolons_in_literals() -> None:
    sql = "CREATE TABLE t (note TEXT DEFAULT 'a;b');\nINSERT INTO t VALUES ('x;y');\n"
    statements = migration_statements(sql)
    assert len(statements) == 2
    assert "'a;b'" in statements[0]
    assert "'x;y'" in statements[1]


def test_integrity_error_is_typed_conflict() -> None:
    with Store.open(":memory:") as store:
        store.execute("INSERT INTO customers (code, name) VALUES ('ACME', 'Acme')")
        with pytest.raises(ConflictError, match="integrity conflict"):
            store.execute("INSERT INTO customers (code, name) VALUES ('ACME', 'Again')")


def test_transaction_rolls_back_on_failure() -> None:
    with Store.open(":memory:") as store:
        with pytest.raises(RuntimeError), store.transaction():
            store.audit(actor="alice", action="x.create", entity_type="x", entity_id=1)
            raise RuntimeError("boom")
        assert store.list_audit() == []


def test_nested_transaction_joins_outer() -> None:
    with Store.open(":memory:") as store:
        with pytest.raises(RuntimeError), store.transaction():
            with store.transaction():
                store.audit(actor="alice", action="x.create", entity_type="x", entity_id=1)
            raise RuntimeError("outer fails after inner succeeded")
        assert store.list_audit() == []


def test_audit_requires_actor_and_filters() -> None:
    with Store.open(":memory:") as store:
        with pytest.raises(ValidationError):
            store.audit(actor="  ", action="x.create", entity_type="x", entity_id=1)
        store.audit(actor="alice", action="customer.create", entity_type="customer", entity_id=7)
        store.audit(actor="bob", action="job.create", entity_type="job", entity_id=3)
        entries = store.list_audit(entity_type="customer")
        assert len(entries) == 1
        assert entries[0].actor == "alice"
        assert entries[0].entity_id == 7
        assert store.list_audit(entity_id=3)[0].action == "job.create"


def test_savepoint_rolls_back_only_its_own_work() -> None:
    with Store.open(":memory:") as store, store.transaction():
        store.audit(actor="alice", action="keep.create", entity_type="x", entity_id=1)
        with pytest.raises(RuntimeError), store.savepoint():
            store.audit(actor="alice", action="drop.create", entity_type="x", entity_id=2)
            raise RuntimeError("row refused")
        store.audit(actor="alice", action="keep.create", entity_type="x", entity_id=3)
        actions = [entry.entity_id for entry in store.list_audit()]
        assert sorted(actions) == [1, 3]


def test_savepoint_outside_transaction_refuses() -> None:
    with (
        Store.open(":memory:") as store,
        pytest.raises(DatabaseError, match="savepoint"),
        store.savepoint(),
    ):
        pass


def test_migration_contiguity_check() -> None:
    check_contiguous(MIGRATIONS)
    with pytest.raises(ValueError, match="contiguous"):
        check_contiguous(((2, "gap", "SELECT 1"),))
