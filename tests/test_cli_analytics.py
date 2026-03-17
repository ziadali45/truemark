"""SLA, retention and activity CLI commands."""

from pathlib import Path

import pytest

from helpers import cli_exit, cli_json, job_create_args


def test_analytics_commands_via_cli(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    job = job_create_args(extra=("--promised-on", "2026-12-15"))
    assert cli_exit(lab_db, capsys, *job) == 0
    period = ("--since", "2026-12-01", "--until", "2026-12-31")
    assert cli_json(lab_db, capsys, "sla", "summary", *period)["completed_jobs"] == 0
    assert cli_json(lab_db, capsys, "sla", "technicians", *period) == []
    assert cli_json(lab_db, capsys, "sla", "branches", *period) == []
    rows = cli_json(lab_db, capsys, "sla", "forecast", "--as-of", "2026-12-25")
    assert rows[0]["job_code"] == "JOB-1"
    retention_argv = ("retention", "report", "--as-of", "2026-12-25", "--years", "7")
    retention = cli_json(lab_db, capsys, *retention_argv)
    assert "calibration_jobs" in {row["record_type"] for row in retention}
    assert cli_json(lab_db, capsys, "activity", "actors")[0]["actor"] == "alice"
    assert cli_json(lab_db, capsys, "activity", "actions")
    entity_argv = ("activity", "entity", "1", "--entity-type", "customer")
    entity = cli_json(lab_db, capsys, *entity_argv)
    assert entity[0]["action"] == "customer.create"
    assert cli_json(lab_db, capsys, "activity", "days", "--limit", "5")[0]["actors"] >= 1
