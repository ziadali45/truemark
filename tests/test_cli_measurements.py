import json
from pathlib import Path

import pytest

from helpers import add_point_cli, create_job_cli, record_cli
from helpers import run_cli as run
from helpers import seed_lab_cli as seed_lab


def test_measurement_flow_shows_decisions(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = tmp_path / "lab.db"
    seed_lab(db)
    create_job_cli(db)
    capsys.readouterr()
    assert add_point_cli(db, extra=("--json",)) == 0
    capsys.readouterr()
    record_cli(db, "as_found", "10.9")
    capsys.readouterr()
    assert record_cli(db, "as_left", "10.45", extra=("--json",)) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["as_found_decision"] == "fail"
    assert payload["as_left_decision"] == "indeterminate"
    assert payload["as_left_error"] == "0.45"
    assert run(db, "measurement", "list", "--job", "1", "--json") == 0
    listing = json.loads(capsys.readouterr().out)
    assert listing["overall_decision"] == "indeterminate"
    assert listing["points"][0]["label"] == "P1"
