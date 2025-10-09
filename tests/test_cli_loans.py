"""Instrument loan CLI round trip."""

from pathlib import Path

import pytest

from helpers import cli_json, seeded_cli


def test_loan_cli_round_trip(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    seeded_cli(db, capsys)
    create = (
        "loan",
        "create",
        "--actor",
        "alice",
        "--code",
        "LOAN-CLI",
        "--instrument",
        "1",
        "--customer",
        "1",
        "--rate-kind",
        "daily",
        "--rate",
        "10.00",
        "--overdue-rate",
        "2.50",
        "--deposit",
        "50.00",
        "--starts-on",
        "2026-12-01",
        "--due-on",
        "2026-12-08",
    )
    created = cli_json(db, capsys, *create)
    assert created["status"] == "reserved"
    assert created["rate_cents"] == 1000
    cli_json(db, capsys, "loan", "checkout", "1", "--actor", "alice", "--on", "2026-12-01")
    returned = cli_json(
        db,
        capsys,
        "loan",
        "return",
        "1",
        "--actor",
        "alice",
        "--on",
        "2026-12-05",
        "--condition",
        "good",
    )
    assert returned["deposit_status"] == "refunded"
    charges = cli_json(db, capsys, "loan", "charges", "1")
    assert charges["rental_cents"] == 4000
    invoice = cli_json(
        db, capsys, "loan", "invoice", "1", "--actor", "alice", "--number", "INV-CLI"
    )
    assert invoice["total_cents"] == 4000
    summary = cli_json(db, capsys, "loan", "summary")
    assert summary[0]["status"] == "invoiced"
    overdue = cli_json(db, capsys, "loan", "overdue", "--as-of", "2026-12-20")
    assert overdue == []
