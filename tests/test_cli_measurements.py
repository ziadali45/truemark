import json
from pathlib import Path

import pytest

from helpers import create_job_cli
from helpers import run_cli as run
from helpers import seed_lab_cli as seed_lab


def test_measurement_flow_shows_decisions(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = tmp_path / "lab.db"
    seed_lab(db)
    create_job_cli(db)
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
