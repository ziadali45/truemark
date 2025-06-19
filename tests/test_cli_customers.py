from pathlib import Path

import pytest

from helpers import cli_exit, cli_json
from helpers import run_cli as run
from test_cli_billing import cli_json_error


def test_init_then_customer_flow(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = tmp_path / "lab.db"
    assert run(db, "init") == 0
    assert "database ready" in capsys.readouterr().out
    payload = cli_json(
        db,
        capsys,
        "customer",
        "create",
        "--actor",
        "alice",
        "--code",
        "ACME",
        "--name",
        "Acme Manufacturing",
    )
    assert payload == {
        "active": True,
        "code": "ACME",
        "email": "",
        "id": 1,
        "name": "Acme Manufacturing",
        "address": "",
        "credit_limit_cents": None,
        "payment_terms_days": 30,
    }
    assert run(db, "customer", "list") == 0
    assert "ACME" in capsys.readouterr().out
    assert run(db, "customer", "show", "1") == 0
    assert "code: ACME" in capsys.readouterr().out


def test_duplicate_customer_exit_1_with_error_code(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = tmp_path / "lab.db"
    cli_exit(db, capsys, "init")
    cli_exit(
        db, capsys, "customer", "create", "--actor", "alice", "--code", "ACME", "--name", "Acme"
    )
    code = run(
        db, "customer", "create", "--actor", "alice", "--code", "ACME", "--name", "Again", "--json"
    )
    assert code == 1
    assert cli_json_error(capsys) == "conflict"


def test_missing_database_exit_2(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = tmp_path / "nope.db"
    assert run(db, "customer", "list", "--json") == 2
    assert cli_json_error(capsys) == "database_error"


def test_technician_flow(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = tmp_path / "lab.db"
    cli_exit(db, capsys, "init")
    payload = cli_json(
        db,
        capsys,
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
    )
    assert payload["competency_level"] == 4
    assert run(db, "technician", "deactivate", "1", "--actor", "alice") == 0
    assert "active: no" in capsys.readouterr().out
