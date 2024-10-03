import json
from pathlib import Path

import pytest

from truemark.cli import main


def run(db: Path, *argv: str) -> int:
    return main(["--db", str(db), *argv])


def test_init_then_customer_flow(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = tmp_path / "lab.db"
    assert run(db, "init") == 0
    assert "database ready" in capsys.readouterr().out
    assert (
        run(
            db,
            "customer",
            "create",
            "--actor",
            "alice",
            "--code",
            "ACME",
            "--name",
            "Acme Manufacturing",
            "--json",
        )
        == 0
    )
    payload = json.loads(capsys.readouterr().out)
    assert payload == {
        "active": True,
        "code": "ACME",
        "email": "",
        "id": 1,
        "name": "Acme Manufacturing",
    }
    assert run(db, "customer", "list") == 0
    assert "ACME" in capsys.readouterr().out
    assert run(db, "customer", "show", "1") == 0
    assert "code: ACME" in capsys.readouterr().out


def test_duplicate_customer_exit_1_with_error_code(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = tmp_path / "lab.db"
    run(db, "init")
    capsys.readouterr()
    run(db, "customer", "create", "--actor", "alice", "--code", "ACME", "--name", "Acme")
    capsys.readouterr()
    code = run(
        db,
        "customer",
        "create",
        "--actor",
        "alice",
        "--code",
        "ACME",
        "--name",
        "Again",
        "--json",
    )
    assert code == 1
    assert json.loads(capsys.readouterr().out)["error"] == "conflict"


def test_missing_database_exit_2(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = tmp_path / "nope.db"
    assert run(db, "customer", "list", "--json") == 2
    assert json.loads(capsys.readouterr().out)["error"] == "database_error"


def test_technician_flow(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = tmp_path / "lab.db"
    run(db, "init")
    capsys.readouterr()
    assert (
        run(
            db,
            "technician",
            "create",
            "--actor",
            "alice",
            "--code",
            "T01",
            "--name",
            "Sam Rivera",
            "--level",
            "4",
            "--json",
        )
        == 0
    )
    payload = json.loads(capsys.readouterr().out)
    assert payload["competency_level"] == 4
    assert run(db, "technician", "deactivate", "1", "--actor", "alice") == 0
    assert "active: False" in capsys.readouterr().out
