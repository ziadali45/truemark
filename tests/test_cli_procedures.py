from pathlib import Path

import pytest

from helpers import cli_exit, cli_json, create_job_cli, create_procedure_cli, drain, run_cli


def test_procedure_cli_flow(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = lab_db
    assert create_job_cli(db) == 0
    drain(capsys)
    assert create_procedure_cli(db) == 0
    drain(capsys)
    assert cli_json(db, capsys, "procedure", "list")[0]["required_competency"] == 3
    added = cli_exit(
        db,
        capsys,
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
    assert run_cli(db, "procedure", "points", "--procedure", "1") == 0
    assert "P1" in capsys.readouterr().out
    listed = cli_json(db, capsys, "procedure", "list", "--type", "caliper")
    assert listed[0]["code"] == "PROC-CAL"
    shown = cli_json(db, capsys, "procedure", "show", "1")
    assert shown["points"][0]["label"] == "P1"
    applied = cli_json(
        db, capsys, "job", "apply-procedure", "1", "--actor", "alice", "--procedure", "1"
    )
    assert applied["procedure_id"] == 1
    assert run_cli(db, "measurement", "list", "--job", "1") == 0
    assert "P1" in capsys.readouterr().out
    assert run_cli(db, "procedure", "deactivate", "1", "--actor", "alice") == 0
