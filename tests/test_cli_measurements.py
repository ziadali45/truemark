from pathlib import Path

import pytest

from helpers import add_point_cli, cli_json, create_job_cli, drain, record_cli


def test_measurement_flow_shows_decisions(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = lab_db
    create_job_cli(db)
    drain(capsys)
    assert add_point_cli(db) == 0
    drain(capsys)
    record_cli(db, "as_found", "10.9")
    drain(capsys)
    assert record_cli(db, "as_left", "10.45") == 0
    drain(capsys)
    listing = cli_json(db, capsys, "measurement", "list", "--job", "1")
    point = listing["points"][0]
    assert point["as_found_decision"] == "fail"
    assert point["as_left_decision"] == "indeterminate"
    assert point["as_left_error"] == "0.45"
    assert listing["overall_decision"] == "indeterminate"
    assert point["label"] == "P1"
