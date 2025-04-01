"""SLA, retention and activity CLI commands."""

from pathlib import Path

import pytest

from helpers import captured_json, drain, run_cli, seed_lab_cli


def test_analytics_commands_via_cli(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    seed_lab_cli(db)
    job = [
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
    ]
    assert run_cli(db, *job) == 0
    drain(capsys)
    summary = ["sla", "summary", "--since", "2026-12-01", "--until", "2026-12-31", "--json"]
    assert run_cli(db, *summary) == 0
    assert captured_json(capsys)["completed_jobs"] == 0
    technicians = ["sla", "technicians", "--since", "2026-12-01", "--until", "2026-12-31", "--json"]
    assert run_cli(db, *technicians) == 0
    assert captured_json(capsys) == []
    branches = ["sla", "branches", "--since", "2026-12-01", "--until", "2026-12-31", "--json"]
    assert run_cli(db, *branches) == 0
    drain(capsys)
    forecast = ["sla", "forecast", "--as-of", "2026-12-25", "--json"]
    assert run_cli(db, *forecast) == 0
    rows = captured_json(capsys)
    assert rows[0]["job_code"] == "JOB-1"
    retention = ["retention", "report", "--as-of", "2026-12-25", "--years", "7", "--json"]
    assert run_cli(db, *retention) == 0
    buckets = {row["record_type"]: row for row in captured_json(capsys)}
    assert "calibration_jobs" in buckets
    assert run_cli(db, "activity", "actors", "--json") == 0
    actors = captured_json(capsys)
    assert actors[0]["actor"] == "alice"
    assert run_cli(db, "activity", "actions", "--json") == 0
    assert captured_json(capsys)
    entity = ["activity", "entity", "1", "--entity-type", "customer", "--json"]
    assert run_cli(db, *entity) == 0
    assert captured_json(capsys)[0]["action"] == "customer.create"
    assert run_cli(db, "activity", "days", "--limit", "5", "--json") == 0
    assert captured_json(capsys)[0]["actors"] >= 1
