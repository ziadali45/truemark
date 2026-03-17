"""Demand forecast CLI commands."""

from pathlib import Path

import pytest

from helpers import cli_exit, cli_json, create_procedure_cli, quiet


def test_forecast_cli_flow(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert quiet(capsys, create_procedure_cli(lab_db)) == 0
    generate_argv = (
        "forecast",
        "generate",
        "--actor",
        "alice",
        "--code",
        "FC-1",
        "--on",
        "2026-12-16",
        "--horizon-months",
        "2",
        "--history-months",
        "3",
    )
    made = cli_json(lab_db, capsys, *generate_argv)
    assert made["status"] == "draft" and made["horizon_months"] == 2
    shown = cli_json(lab_db, capsys, "forecast", "show", "1")
    assert shown["code"] == "FC-1"
    lines = cli_json(lab_db, capsys, "forecast", "lines", "1")
    assert [line["period"] for line in lines] == ["2027-01", "2027-02"]
    summary = cli_json(lab_db, capsys, "forecast", "summary", "1")
    assert summary["periods"] == 2 and summary["procedures"] == 1
    periods = cli_json(lab_db, capsys, "forecast", "periods", "1")
    assert periods[0]["period"] == "2027-01"
    approved = cli_json(lab_db, capsys, "forecast", "approve", "1", "--actor", "bob")
    assert approved["status"] == "approved"
    listed = cli_json(lab_db, capsys, "forecast", "list", "--status", "approved")
    assert [row["code"] for row in listed] == ["FC-1"]
    assert cli_exit(lab_db, capsys, "forecast", "approve", "1", "--actor", "bob") == 1
    accuracy = cli_json(lab_db, capsys, "forecast", "accuracy", "1", "--as-of", "2027-02-01")
    assert accuracy["scored_lines"] == 1 and accuracy["pending_lines"] == 1
    scored_argv = ("forecast", "accuracy-lines", "1", "--as-of", "2027-02-01")
    scored = cli_json(lab_db, capsys, *scored_argv)
    assert scored[0]["period"] == "2027-01" and scored[0]["actual_jobs"] == 0
