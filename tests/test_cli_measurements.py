import json
from pathlib import Path

import pytest

from test_cli_customers import run
from test_cli_jobs import seed_lab


def test_measurement_flow_shows_decisions(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = tmp_path / "lab.db"
    seed_lab(db)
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
    )
    capsys.readouterr()
    assert (
        run(
            db,
            "measurement",
            "add",
            "--actor",
            "alice",
            "--job",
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
            "--json",
        )
        == 0
    )
    capsys.readouterr()
    run(
        db,
        "measurement",
        "record",
        "1",
        "--actor",
        "alice",
        "--phase",
        "as_found",
        "--value",
        "10.9",
    )
    capsys.readouterr()
    assert (
        run(
            db,
            "measurement",
            "record",
            "1",
            "--actor",
            "alice",
            "--phase",
            "as_left",
            "--value",
            "10.45",
            "--json",
        )
        == 0
    )
    payload = json.loads(capsys.readouterr().out)
    assert payload["as_found_decision"] == "fail"
    assert payload["as_left_decision"] == "indeterminate"
    assert payload["as_left_error"] == "0.45"
    assert run(db, "measurement", "list", "--job", "1", "--json") == 0
    listing = json.loads(capsys.readouterr().out)
    assert listing["overall_decision"] == "indeterminate"
    assert listing["points"][0]["label"] == "P1"
