import json
from pathlib import Path

import pytest

from helpers import create_job_cli, run_cli


def test_procedure_cli_flow(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = lab_db
    assert create_job_cli(db) == 0
    capsys.readouterr()
    created = run_cli(
        db,
        "procedure",
        "create",
        "--actor",
        "alice",
        "--code",
        "PROC-CAL",
        "--name",
        "Caliper calibration",
        "--type",
        "caliper",
        "--required-level",
        "3",
        "--json",
    )
    assert created == 0
    assert json.loads(capsys.readouterr().out)["required_competency"] == 3
    added = run_cli(
        db,
        "procedure",
        "add-point",
        "--actor",
        "alice",
        "--procedure",
        "1",
        "--label",
        "P1",
        "--nominal",
        "10",
        "--unit",
        "mm",
        "--tolerance-plus",
        "0.5",
        "--tolerance-minus",
        "0.5",
        "--uncertainty",
        "0.1",
    )
    assert added == 0
    capsys.readouterr()
    assert run_cli(db, "procedure", "points", "--procedure", "1") == 0
    assert "P1" in capsys.readouterr().out
    assert run_cli(db, "procedure", "list", "--type", "caliper", "--json") == 0
    assert json.loads(capsys.readouterr().out)[0]["code"] == "PROC-CAL"
    assert run_cli(db, "procedure", "show", "1", "--json") == 0
    shown = json.loads(capsys.readouterr().out)
    assert shown["points"][0]["label"] == "P1"
    applied = run_cli(
        db, "job", "apply-procedure", "1", "--actor", "alice", "--procedure", "1", "--json"
    )
    assert applied == 0
    assert json.loads(capsys.readouterr().out)["procedure_id"] == 1
    assert run_cli(db, "measurement", "list", "--job", "1") == 0
    assert "P1" in capsys.readouterr().out
    assert run_cli(db, "procedure", "deactivate", "1", "--actor", "alice") == 0
