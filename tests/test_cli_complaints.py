"""Complaint workflow through the CLI."""

from pathlib import Path

import pytest

from helpers import cli_json


def receive_cli(
    db: Path, capsys: pytest.CaptureFixture[str], code: str, category: str, on: str, **extra: str
) -> dict:
    argv = [
        "complaint",
        "receive",
        "--actor",
        "alice",
        "--code",
        code,
        "--customer",
        "1",
        "--channel",
        "email",
        "--category",
        category,
        "--description",
        f"Complaint {code} raised by the customer",
        "--on",
        on,
    ]
    for flag, value in extra.items():
        argv += [f"--{flag.replace('_', '-')}", value]
    return cli_json(db, capsys, *argv)


def transition_cli(
    db: Path, capsys: pytest.CaptureFixture[str], verb: str, on: str, *extra: str
) -> dict:
    return cli_json(db, capsys, "complaint", verb, "1", "--actor", "alice", "--on", on, *extra)


def test_complaint_cli_flow(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    received = receive_cli(
        lab_db, capsys, "CMP-CLI", "certificate", "2026-12-01", severity="critical"
    )
    assert received["status"] == "received"
    assert received["response_due_on"] == "2026-12-03"
    acknowledged = transition_cli(lab_db, capsys, "acknowledge", "2026-12-01", "--owner", "sam")
    assert acknowledged["owner"] == "sam"
    transition_cli(lab_db, capsys, "investigate", "2026-12-02", "--note", "Checking the job record")
    responded = transition_cli(
        lab_db,
        capsys,
        "respond",
        "2026-12-02",
        "--response",
        "Corrected certificate issued",
        "--root-cause",
        "Serial transcribed from the wrong label",
        "--corrective-action",
        "Barcode check at certificate review",
    )
    assert responded["status"] == "responded"
    closed = transition_cli(lab_db, capsys, "close", "2026-12-03", "--satisfaction", "5")
    assert closed["satisfaction"] == 5
    events = cli_json(lab_db, capsys, "complaint", "events", "1")
    assert [event["kind"] for event in events][-1] == "closed"
    summary = cli_json(
        lab_db, capsys, "complaint", "summary", "--from", "2026-12-01", "--to", "2026-12-31"
    )
    assert summary["received"] == 1
    assert summary["average_satisfaction"] == 5.0


def test_complaint_cli_ageing_and_reject(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    receive_cli(lab_db, capsys, "CMP-LATE", "billing", "2026-11-01")
    ageing = cli_json(lab_db, capsys, "complaint", "ageing", "--as-of", "2026-12-01")
    assert ageing[0]["complaint_code"] == "CMP-LATE"
    assert ageing[0]["days_overdue"] == 20
    shown = cli_json(lab_db, capsys, "complaint", "show", "1")
    assert shown["category"] == "billing"
    rejected = transition_cli(
        lab_db,
        capsys,
        "reject",
        "2026-12-02",
        "--reason",
        "Second charge was the agreed expedite fee",
    )
    assert rejected["status"] == "rejected"
    listed = cli_json(lab_db, capsys, "complaint", "list", "--status", "rejected")
    assert [row["code"] for row in listed] == ["CMP-LATE"]
