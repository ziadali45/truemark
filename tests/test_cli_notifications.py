"""Notification CLI: generate, export, acknowledge."""

from pathlib import Path

import pytest

from helpers import cli_json, create_instrument_cli, drain, seeded_cli


def test_notification_flow_via_cli(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    seeded_cli(db, capsys)
    created = create_instrument_cli(
        db,
        code="CAL-2",
        description="Micrometer",
        serial="SN-2",
        instrument_type="micrometer",
        extra=("--last-calibrated-on", "2026-01-31"),
    )
    assert created == 0
    drain(capsys)
    result = cli_json(
        db,
        capsys,
        "notification",
        "generate-due",
        "--actor",
        "alice",
        "--code",
        "DUE-CLI",
        "--as-of",
        "2027-01-15",
        "--within-days",
        "30",
    )
    assert result["queued"] == 1
    assert result["batch_code"] == "DUE-CLI"
    batches = cli_json(db, capsys, "notification", "list")
    assert [batch["code"] for batch in batches] == ["DUE-CLI"]
    notices = cli_json(db, capsys, "notification", "notices", "1")
    assert notices[0]["status"] == "queued"
    assert cli_json(db, capsys, "notification", "counts", "1")["total"] == 1
    exported = cli_json(
        db,
        capsys,
        "notification",
        "export",
        "1",
        "--actor",
        "alice",
        "--format",
        "csv",
        "--as-of",
        "2027-01-15",
    )
    assert exported["format"] == "csv"
    assert "DUE-CLI" in exported["content"]
    ack = cli_json(
        db, capsys, "notification", "acknowledge", "1", "--actor", "alice", "--on", "2027-01-16"
    )
    assert ack["status"] == "acknowledged"
    overdue = cli_json(
        db,
        capsys,
        "notification",
        "generate-overdue",
        "--actor",
        "alice",
        "--code",
        "DIG-CLI",
        "--as-of",
        "2027-01-20",
    )
    assert overdue["batch_code"] == "DIG-CLI"
    ready = cli_json(
        db,
        capsys,
        "notification",
        "generate-certificates",
        "--actor",
        "alice",
        "--code",
        "RDY-CLI",
        "--as-of",
        "2027-01-20",
    )
    assert ready["queued"] == 0
