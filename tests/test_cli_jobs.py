from pathlib import Path

import pytest

from helpers import cli_exit, cli_json, create_job_cli, job_create_args, quiet
from helpers import run_cli as run
from test_cli_billing import cli_json_error


def test_job_flow_with_dollar_price(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    payload = cli_json(lab_db, capsys, *job_create_args(price="150.50"))
    assert payload["price_cents"] == 15050
    assert payload["status"] == "received"
    assert run(lab_db, "job", "transition", "1", "--actor", "alice", "--to", "scheduled") == 0
    assert "status: scheduled" in capsys.readouterr().out
    assert run(lab_db, "job", "list", "--status", "scheduled") == 0
    assert "JOB-1" in capsys.readouterr().out


def test_job_fractional_cents_and_bad_transition(
    lab_db: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    bad = run(lab_db, *job_create_args(assigned=False, price="10.005"), "--json")
    assert bad == 2
    assert cli_json_error(capsys) == "validation_error"
    quiet(capsys, create_job_cli(lab_db, assigned=False))
    transition = ("job", "transition", "1", "--actor", "alice", "--to", "completed", "--json")
    assert run(lab_db, *transition) == 1
    assert cli_json_error(capsys) == "invalid_transition"


def test_job_decision_rule_cli(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    quiet(capsys, create_job_cli(lab_db))
    assert cli_json(lab_db, capsys, "job", "show", "1")["decision_rule"] == "guard_band"
    changed = cli_json(
        lab_db, capsys, "job", "decision-rule", "1", "--actor", "alice", "--rule", "simple"
    )
    assert changed["decision_rule"] == "simple"
    strict = ("job", "decision-rule", "1", "--actor", "alice", "--rule", "strict")
    assert cli_exit(lab_db, capsys, *strict) == 2
