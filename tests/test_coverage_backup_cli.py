"""Backup audit CLI commands."""

from pathlib import Path

import pytest

from helpers import ACTOR, captured_json, run_cli


def test_backup_audit_cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = tmp_path / "lab.db"
    backup = tmp_path / "backup.db"
    assert run_cli(db, "init") == 0
    capsys.readouterr()
    args = ("backup", "create", "--actor", ACTOR, "--output", str(backup), "--json")
    assert run_cli(db, *args) == 0
    capsys.readouterr()
    assert run_cli(db, "backup", "inventory", "--file", str(backup), "--json") == 0
    inventory = captured_json(capsys)
    assert any(row["table"] == "customers" for row in inventory)
    compare = ("backup", "compare", "--before", str(backup), "--after", str(backup), "--json")
    assert run_cli(db, *compare) == 0
    assert captured_json(capsys) == []
    assert run_cli(db, "backup", "drill", "--file", str(backup), "--json") == 0
    drill = captured_json(capsys)
    assert drill["healthy"] is True
    assert drill["tables"] >= 20
