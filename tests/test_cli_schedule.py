import json
from pathlib import Path

import pytest

from helpers import create_job_cli, run_cli


def test_schedule_reports(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = lab_db
    # Seeded job has no promised date through create_job_cli; add one
    # directly with a promised date for the scheduling reports.
    assert create_job_cli(db) == 0
    capsys.readouterr()
    assert run_cli(db, "schedule", "workload", "--as-of", "2026-12-20", "--json") == 0
    workload = json.loads(capsys.readouterr().out)
    assert workload[0]["code"] == "T01"
    assert workload[0]["open_jobs"] == 1
    assert workload[0]["unpromised_jobs"] == 1
    assert run_cli(db, "schedule", "risk", "--as-of", "2026-12-20", "--json") == 0
    assert json.loads(capsys.readouterr().out) == []
    assert run_cli(db, "schedule", "escalation", "--as-of", "2026-12-20") == 0
    assert capsys.readouterr().out.strip() == "(none)"
    impact = run_cli(
        db,
        "schedule",
        "standard-impact",
        "--as-of",
        "2027-06-15",
        "--within-days",
        "30",
        "--json",
    )
    assert impact == 0
    rows = json.loads(capsys.readouterr().out)
    assert rows[0]["code"] == "STD-1"
    assert rows[0]["open_jobs"] == 1
    assert run_cli(db, "schedule", "risk", "--within-days", "-1", "--json") == 2
    assert json.loads(capsys.readouterr().out)["error"] == "validation_error"
