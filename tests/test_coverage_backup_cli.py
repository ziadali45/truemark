"""Backup audit CLI commands."""

from pathlib import Path

import pytest

from helpers import ACTOR, cli_json, drain, run_cli


def test_backup_audit_cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = tmp_path / "lab.db"
    backup = tmp_path / "backup.db"
    assert run_cli(db, "init") == 0
    drain(capsys)
    created = run_cli(db, "backup", "create", "--actor", ACTOR, "--output", str(backup))
    assert created == 0
    drain(capsys)
    inventory = cli_json(db, capsys, "backup", "inventory", "--file", str(backup))
    assert any(row["table"] == "customers" for row in inventory)
    compared = cli_json(
        db, capsys, "backup", "compare", "--before", str(backup), "--after", str(backup)
    )
    assert compared == []
    drill = cli_json(db, capsys, "backup", "drill", "--file", str(backup))
    assert drill["healthy"] is True
    assert drill["tables"] >= 20
