from pathlib import Path

import pytest

from helpers import cli_json, create_job_cli, drain, run_cli
from test_cli_billing import cli_json_error


def test_schedule_reports(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = lab_db
    assert create_job_cli(db) == 0
    drain(capsys)
    workload = cli_json(db, capsys, "schedule", "workload", "--as-of", "2026-12-20")
    assert workload[0]["code"] == "T01"
    assert workload[0]["open_jobs"] == 1
    assert workload[0]["unpromised_jobs"] == 1
    assert cli_json(db, capsys, "schedule", "risk", "--as-of", "2026-12-20") == []
    assert run_cli(db, "schedule", "escalation", "--as-of", "2026-12-20") == 0
    assert capsys.readouterr().out.strip() == "(none)"
    rows = cli_json(
        db,
        capsys,
        "schedule",
        "standard-impact",
        "--as-of",
        "2027-06-15",
        "--within-days",
        "30",
    )
    assert rows[0]["code"] == "STD-1"
    assert rows[0]["open_jobs"] == 1
    assert run_cli(db, "schedule", "risk", "--within-days", "-1", "--json") == 2
    assert cli_json_error(capsys) == "validation_error"
