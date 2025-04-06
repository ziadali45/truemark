"""SLA, retention and activity CLI commands."""

from pathlib import Path

import pytest

from helpers import cli_json, drain, run_cli, seeded_cli


def test_analytics_commands_via_cli(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    seeded_cli(db, capsys)
    job = (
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
        "--promised-on",
        "2026-12-15",
        "--technician",
        "1",
        "--standard",
        "1",
    )
    assert run_cli(db, *job) == 0
    drain(capsys)
    period = ("--since", "2026-12-01", "--until", "2026-12-31")
    assert cli_json(db, capsys, "sla", "summary", *period)["completed_jobs"] == 0
    assert cli_json(db, capsys, "sla", "technicians", *period) == []
    assert cli_json(db, capsys, "sla", "branches", *period) == []
    rows = cli_json(db, capsys, "sla", "forecast", "--as-of", "2026-12-25")
    assert rows[0]["job_code"] == "JOB-1"
    retention = cli_json(db, capsys, "retention", "report", "--as-of", "2026-12-25", "--years", "7")
    assert "calibration_jobs" in {row["record_type"] for row in retention}
    assert cli_json(db, capsys, "activity", "actors")[0]["actor"] == "alice"
    assert cli_json(db, capsys, "activity", "actions")
    entity = cli_json(db, capsys, "activity", "entity", "1", "--entity-type", "customer")
    assert entity[0]["action"] == "customer.create"
    assert cli_json(db, capsys, "activity", "days", "--limit", "5")[0]["actors"] >= 1
