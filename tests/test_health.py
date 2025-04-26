"""Database health checks."""

import os
from pathlib import Path

import pytest

from helpers import captured_json, run_cli
from truemark.health import check_health
from truemark.schema import MIGRATIONS
from truemark.store import Store


def test_health_ok(store: Store) -> None:
    report = check_health(store)
    assert report.ok
    assert report.integrity == "ok"
    assert report.foreign_key_violations == 0
    assert report.schema_version == len(MIGRATIONS)
    assert report.problems == ()
    assert report.page_count > 0
    assert report.freelist_pages >= 0
    assert report.journal_mode in {"memory", "delete", "wal", "truncate", "persist"}
    assert report.table_count > 20
    assert report.audit_entries >= 0
    assert report.encoding == "UTF-8"


def test_health_flags_wide_permissions(tmp_path: Path) -> None:
    if os.name != "posix":
        pytest.skip("POSIX permissions only")
    db = tmp_path / "lab.db"
    with Store.open(db, create=True) as store:
        os.chmod(db, 0o644)
        report = check_health(store)
    assert not report.ok
    assert any("permissions" in problem for problem in report.problems)


def test_health_cli(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run_cli(lab_db, "health", "--json") == 0
    payload = captured_json(capsys)
    assert payload["ok"] is True
    assert payload["integrity"] == "ok"
    assert payload["size_bytes"] > 0
