import os
import sqlite3
import stat
from pathlib import Path

import pytest

from helpers import make_customer
from truemark.backup import create_backup, verify_backup
from truemark.errors import ConflictError, DatabaseError, ValidationError
from truemark.schema import MIGRATIONS
from truemark.store import Store


def seeded_db(tmp_path: Path) -> Path:
    path = tmp_path / "lab.db"
    with Store.open(path, create=True) as store:
        make_customer(store)
    return path


def test_create_and_verify_backup(tmp_path: Path) -> None:
    db = seeded_db(tmp_path)
    destination = tmp_path / "backup.db"
    with Store.open(db) as store:
        info = create_backup(store, actor="alice", destination=destination)
    assert info.schema_version == len(MIGRATIONS)
    assert info.integrity == "ok"
    assert info.customers == 1
    assert stat.S_IMODE(os.stat(destination).st_mode) == 0o600
    assert verify_backup(destination).customers == 1
    with Store.open(destination) as restored:
        actions = [entry.action for entry in restored.list_audit()]
    assert "database.backup" in actions


def test_backup_without_hardlink_support(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    db = seeded_db(tmp_path)
    destination = tmp_path / "backup.db"

    def no_link(source: Path, target: Path) -> None:
        raise OSError("hard links not supported")

    monkeypatch.setattr(os, "link", no_link)
    with Store.open(db) as store:
        info = create_backup(store, actor="alice", destination=destination)
    assert info.integrity == "ok"
    assert stat.S_IMODE(os.stat(destination).st_mode) == 0o600
    assert verify_backup(destination).customers == 1


def test_backup_refusals(tmp_path: Path) -> None:
    db = seeded_db(tmp_path)
    destination = tmp_path / "backup.db"
    destination.write_bytes(b"existing")
    with Store.open(db) as store:
        with pytest.raises(ConflictError, match="already exists"):
            create_backup(store, actor="alice", destination=destination)
        with pytest.raises(ValidationError, match="must differ"):
            create_backup(store, actor="alice", destination=db, force=True)
        with pytest.raises(ValidationError, match="directory does not exist"):
            create_backup(store, actor="alice", destination=tmp_path / "no" / "b.db")
        info = create_backup(store, actor="alice", destination=destination, force=True)
    assert info.integrity == "ok"


def test_verify_refuses_garbage_and_foreign_databases(tmp_path: Path) -> None:
    garbage = tmp_path / "garbage.db"
    garbage.write_bytes(b"not a database at all")
    with pytest.raises(DatabaseError):
        verify_backup(garbage)
    foreign = tmp_path / "foreign.db"
    conn = sqlite3.connect(str(foreign))
    conn.execute("CREATE TABLE things (id INTEGER)")
    conn.commit()
    conn.close()
    with pytest.raises(DatabaseError, match="not a Truemark database"):
        verify_backup(foreign)
    with pytest.raises(ValidationError, match="does not exist"):
        verify_backup(tmp_path / "missing.db")


def test_verify_refuses_future_schema(tmp_path: Path) -> None:
    db = seeded_db(tmp_path)
    destination = tmp_path / "backup.db"
    with Store.open(db) as store:
        create_backup(store, actor="alice", destination=destination)
    conn = sqlite3.connect(str(destination))
    conn.execute(
        "INSERT INTO schema_migrations (version, name, applied_at) VALUES (?, 'future', 'x')",
        (len(MIGRATIONS) + 1,),
    )
    conn.commit()
    conn.close()
    with pytest.raises(DatabaseError, match="schema version"):
        verify_backup(destination)
