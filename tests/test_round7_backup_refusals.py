"""Backup verification refusals for non-Truemark files."""

import sqlite3
from pathlib import Path

import pytest

from truemark.backup import restore_backup, verify_backup
from truemark.errors import DatabaseError, ValidationError


def _sqlite_file(path: Path, statements: list[str]) -> Path:
    conn = sqlite3.connect(str(path))
    try:
        for statement in statements:
            conn.execute(statement)
        conn.commit()
    finally:
        conn.close()
    return path


def test_verify_backup_refusals(tmp_path: Path) -> None:
    with pytest.raises(ValidationError, match="does not exist"):
        verify_backup(tmp_path / "missing.db")
    plain = _sqlite_file(tmp_path / "plain.db", ["CREATE TABLE things (id INTEGER)"])
    with pytest.raises(DatabaseError, match="not a Truemark database"):
        verify_backup(plain)
    future = _sqlite_file(
        tmp_path / "future.db",
        [
            "CREATE TABLE schema_migrations (version INTEGER)",
            "INSERT INTO schema_migrations VALUES (9999)",
        ],
    )
    with pytest.raises(DatabaseError, match="schema version 9999"):
        verify_backup(future)
    broken = _sqlite_file(
        tmp_path / "broken.db",
        [
            "CREATE TABLE schema_migrations (version INTEGER)",
            "INSERT INTO schema_migrations VALUES (78)",
        ],
    )
    with pytest.raises(DatabaseError, match="missing table"):
        verify_backup(broken)
    garbage = tmp_path / "garbage.db"
    garbage.write_bytes(b"not a database at all, just text padding........")
    with pytest.raises(DatabaseError):
        verify_backup(garbage)


def test_restore_backup_refusals(tmp_path: Path) -> None:
    source = _sqlite_file(tmp_path / "source.db", ["CREATE TABLE things (id INTEGER)"])
    with pytest.raises(ValidationError, match="different files"):
        restore_backup(source, source, actor="alice")
    with pytest.raises(DatabaseError, match="not a Truemark database"):
        restore_backup(source, tmp_path / "target.db", actor="alice")
