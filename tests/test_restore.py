import os
import stat
from pathlib import Path

import pytest

from helpers import make_customer
from truemark.backup import create_backup, restore_backup
from truemark.customers import list_customers
from truemark.errors import ConflictError, DatabaseError, ValidationError
from truemark.store import Store


def make_backup(tmp_path: Path) -> Path:
    db = tmp_path / "lab.db"
    backup = tmp_path / "backup.db"
    with Store.open(db, create=True) as store:
        make_customer(store)
        create_backup(store, actor="alice", destination=backup)
    return backup


def test_restore_to_new_target(tmp_path: Path) -> None:
    backup = make_backup(tmp_path)
    target = tmp_path / "restored.db"
    info = restore_backup(backup, target, actor="alice")
    assert info.customers == 1
    assert stat.S_IMODE(os.stat(target).st_mode) == 0o600
    with Store.open(target) as store:
        assert [c.code for c in list_customers(store)] == ["ACME"]
        actions = [entry.action for entry in store.list_audit()]
    assert "database.restore" in actions


def test_restore_over_existing_requires_force(tmp_path: Path) -> None:
    backup = make_backup(tmp_path)
    target = tmp_path / "lab.db"
    with pytest.raises(ConflictError, match="already exists"):
        restore_backup(backup, target, actor="alice")
    info = restore_backup(backup, target, actor="alice", force=True)
    assert info.path == str(target)


def test_restore_refusals_leave_target_untouched(tmp_path: Path) -> None:
    backup = make_backup(tmp_path)
    target = tmp_path / "lab.db"
    before = target.read_bytes()
    garbage = tmp_path / "garbage.db"
    garbage.write_bytes(b"junk")
    with pytest.raises(DatabaseError):
        restore_backup(garbage, target, actor="alice", force=True)
    with pytest.raises(ValidationError, match="different files"):
        restore_backup(backup, backup, actor="alice", force=True)
    with pytest.raises(ValidationError, match="actor"):
        restore_backup(backup, tmp_path / "new.db", actor=" ")
    assert target.read_bytes() == before
