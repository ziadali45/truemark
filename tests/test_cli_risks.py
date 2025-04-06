"""Risk register CLI flow."""

from pathlib import Path

import pytest

from helpers import cli_json, seeded_cli


def test_risk_flow_via_cli(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    seeded_cli(db, capsys)
    created = cli_json(
        db,
        capsys,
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
    assert created["code"] == "RISK-CLI"
    listed = cli_json(db, capsys, "risk", "list")
    assert listed[0]["score"] == 20
    assert listed[0]["band"] == "high"
    overdue = cli_json(db, capsys, "risk", "overdue-reviews", "--as-of", "2026-12-25")
    assert [row["code"] for row in overdue] == ["RISK-CLI"]
    summary = cli_json(db, capsys, "risk", "summary")
    assert summary["high"] == 1
    updated = cli_json(
        db,
        capsys,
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
    assert updated["status"] == "mitigated"
