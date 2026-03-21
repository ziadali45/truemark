"""Risk register CLI flow."""

from pathlib import Path

import pytest

from helpers import cli_json


def test_risk_flow_via_cli(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    create_argv = (
        "risk",
        "create",
        "--actor",
        "alice",
        "--code",
        "RISK-CLI",
        "--title",
        "Standard expiry",
        "--category",
        "technical",
        "--likelihood",
        "4",
        "--impact",
        "5",
        "--owner",
        "alice",
        "--review-on",
        "2026-12-01",
    )
    created = cli_json(lab_db, capsys, *create_argv)
    assert created["code"] == "RISK-CLI"
    listed = cli_json(lab_db, capsys, "risk", "list")
    assert listed[0]["score"] == 20
    assert listed[0]["band"] == "high"
    overdue = cli_json(lab_db, capsys, "risk", "overdue-reviews", "--as-of", "2026-12-25")
    assert [row["code"] for row in overdue] == ["RISK-CLI"]
    summary = cli_json(lab_db, capsys, "risk", "summary")
    assert summary["high"] == 1
    status_argv = (
        "risk",
        "status",
        "1",
        "--actor",
        "alice",
        "--status",
        "mitigated",
        "--review-on",
        "2027-03-01",
    )
    updated = cli_json(lab_db, capsys, *status_argv)
    assert updated["status"] == "mitigated"
