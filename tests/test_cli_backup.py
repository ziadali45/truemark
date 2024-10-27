from pathlib import Path

import pytest

from helpers import captured_json
from helpers import run_cli as run


def test_backup_verify_restore_flow(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = tmp_path / "lab.db"
    backup = tmp_path / "backup.db"
    run(db, "init")
    run(db, "customer", "create", "--actor", "alice", "--code", "ACME", "--name", "Acme")
    capsys.readouterr()
    assert run(db, "backup", "create", "--actor", "alice", "--output", str(backup)) == 0
    assert "backup written" in capsys.readouterr().out
    assert run(db, "backup", "create", "--actor", "alice", "--output", str(backup)) == 1
    capsys.readouterr()
    assert run(db, "backup", "verify", "--file", str(backup), "--json") == 0
    assert captured_json(capsys)["customers"] == 1
    # Restore over the live database needs --force, then succeeds.
    assert run(db, "restore", "--actor", "alice", "--from", str(backup)) == 1
    capsys.readouterr()
    assert run(db, "restore", "--actor", "alice", "--from", str(backup), "--force") == 0
    assert "database restored" in capsys.readouterr().out
    assert run(db, "customer", "list") == 0
    assert "ACME" in capsys.readouterr().out


def test_restore_onto_missing_database_and_garbage_refusal(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = tmp_path / "source.db"
    backup = tmp_path / "backup.db"
    run(source, "init")
    run(source, "backup", "create", "--actor", "alice", "--output", str(backup))
    target = tmp_path / "fresh.db"
    capsys.readouterr()
    assert run(target, "restore", "--actor", "alice", "--from", str(backup)) == 0
    capsys.readouterr()
    garbage = tmp_path / "garbage.db"
    garbage.write_bytes(b"junk")
    assert run(target, "restore", "--actor", "alice", "--from", str(garbage), "--force") == 2
    assert "database_error" in capsys.readouterr().err
    assert run(target, "summary") == 0  # untouched by the refused restore
