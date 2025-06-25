from pathlib import Path

import pytest

from helpers import cli_exit, cli_json, create_job_cli, drain
from helpers import run_cli as run
from test_cli_billing import cli_json_error


def test_job_flow_with_dollar_price(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = lab_db
    payload = cli_json(
        db,
        capsys,
        "job",
        "create",
        "--actor",
        "alice",
        "--code",
        "JOB-1",
        "--instrument",
        "1",
        "--received-on",
        "2026-12-01",
        "--technician",
        "1",
        "--standard",
        "1",
        "--price",
        "150.50",
    )
    assert payload["price_cents"] == 15050
    assert payload["status"] == "received"
    assert run(db, "job", "transition", "1", "--actor", "alice", "--to", "scheduled") == 0
    assert "status: scheduled" in capsys.readouterr().out
    assert run(db, "job", "list", "--status", "scheduled") == 0
    assert "JOB-1" in capsys.readouterr().out


def test_job_fractional_cents_and_bad_transition(
    lab_db: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = lab_db
    bad = run(
        db,
        "job",
        "create",
        "--actor",
        "alice",
        "--code",
        "JOB-1",
        "--instrument",
        "1",
        "--received-on",
        "2026-12-01",
        "--price",
        "10.005",
        "--json",
    )
    assert bad == 2
    assert cli_json_error(capsys) == "validation_error"
    create_job_cli(db, assigned=False)
    drain(capsys)
    assert run(db, "job", "transition", "1", "--actor", "alice", "--to", "completed", "--json") == 1
    assert cli_json_error(capsys) == "invalid_transition"


def test_job_decision_rule_cli(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = lab_db
    create_job_cli(db)
    drain(capsys)
    assert cli_json(db, capsys, "job", "show", "1")["decision_rule"] == "guard_band"
    changed = cli_json(
        db, capsys, "job", "decision-rule", "1", "--actor", "alice", "--rule", "simple"
    )
    assert changed["decision_rule"] == "simple"
    assert (
        cli_exit(db, capsys, "job", "decision-rule", "1", "--actor", "alice", "--rule", "strict")
        == 2
    )
