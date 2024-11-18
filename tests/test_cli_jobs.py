from pathlib import Path

import pytest

from helpers import captured_json, create_job_cli
from helpers import run_cli as run


def test_job_flow_with_dollar_price(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = lab_db
    assert (
        run(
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
            "--technician",
            "1",
            "--standard",
            "1",
            "--price",
            "150.50",
            "--json",
        )
        == 0
    )
    payload = captured_json(capsys)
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
    assert (
        run(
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
        == 2
    )
    assert captured_json(capsys)["error"] == "validation_error"
    create_job_cli(db, assigned=False)
    capsys.readouterr()
    assert run(db, "job", "transition", "1", "--actor", "alice", "--to", "completed", "--json") == 1
    assert captured_json(capsys)["error"] == "invalid_transition"


def test_job_decision_rule_cli(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = lab_db
    create_job_cli(db)
    capsys.readouterr()
    assert run(db, "job", "show", "1", "--json") == 0
    assert captured_json(capsys)["decision_rule"] == "guard_band"
    assert (
        run(db, "job", "decision-rule", "1", "--actor", "alice", "--rule", "simple", "--json") == 0
    )
    assert captured_json(capsys)["decision_rule"] == "simple"
    assert run(db, "job", "decision-rule", "1", "--actor", "alice", "--rule", "strict") == 2
    capsys.readouterr()
