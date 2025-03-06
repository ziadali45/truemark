"""Notification CLI: generate, export, acknowledge."""

from pathlib import Path

import pytest

from helpers import captured_json, drain, run_cli, seed_lab_cli


def test_notification_flow_via_cli(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    seed_lab_cli(db)
    drain(capsys)
    instrument = [
        "instrument",
        "create",
        "--actor",
        "alice",
        "--customer",
        "1",
        "--code",
        "CAL-2",
        "--description",
        "Micrometer",
        "--serial",
        "SN-2",
        "--interval-months",
        "12",
        "--type",
        "micrometer",
        "--last-calibrated-on",
        "2026-01-31",
    ]
    assert run_cli(db, *instrument) == 0
    drain(capsys)
    generate = [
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
        "--json",
    ]
    assert run_cli(db, *generate) == 0
    result = captured_json(capsys)
    assert result["queued"] == 1
    assert result["batch_code"] == "DUE-CLI"
    assert run_cli(db, "notification", "list", "--json") == 0
    batches = captured_json(capsys)
    assert [batch["code"] for batch in batches] == ["DUE-CLI"]
    assert run_cli(db, "notification", "notices", "1", "--json") == 0
    notices = captured_json(capsys)
    assert notices[0]["status"] == "queued"
    assert run_cli(db, "notification", "counts", "1", "--json") == 0
    assert captured_json(capsys)["total"] == 1
    export = [
        "notification",
        "export",
        "1",
        "--actor",
        "alice",
        "--format",
        "csv",
        "--as-of",
        "2027-01-15",
        "--json",
    ]
    assert run_cli(db, *export) == 0
    exported = captured_json(capsys)
    assert exported["format"] == "csv"
    assert "DUE-CLI" in exported["content"]
    ack = ["notification", "acknowledge", "1", "--actor", "alice", "--on", "2027-01-16", "--json"]
    assert run_cli(db, *ack) == 0
    assert captured_json(capsys)["status"] == "acknowledged"
    overdue = [
        "notification",
        "generate-overdue",
        "--actor",
        "alice",
        "--code",
        "DIG-CLI",
        "--as-of",
        "2027-01-20",
        "--json",
    ]
    assert run_cli(db, *overdue) == 0
    assert captured_json(capsys)["batch_code"] == "DIG-CLI"
    ready = [
        "notification",
        "generate-certificates",
        "--actor",
        "alice",
        "--code",
        "RDY-CLI",
        "--as-of",
        "2027-01-20",
        "--json",
    ]
    assert run_cli(db, *ready) == 0
    assert captured_json(capsys)["queued"] == 0
