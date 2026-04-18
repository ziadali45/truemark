"""CLI quotation flow: create, price, send, accept."""

from pathlib import Path

import pytest

from helpers import cli_json, quiet, run_cli


def test_quotation_cli_flow(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    created = cli_json(
        lab_db,
        capsys,
        "quotation",
        "create",
        "--actor",
        "alice",
        "--code",
        "Q-1",
        "--customer",
        "1",
        "--issued-on",
        "2026-12-01",
        "--valid-until",
        "2026-12-31",
    )
    assert created["status"] == "draft"
    line = cli_json(
        lab_db,
        capsys,
        "quotation",
        "add-line",
        "--actor",
        "alice",
        "--quotation",
        "1",
        "--instrument",
        "1",
        "--price",
        "125.50",
    )
    assert line["unit_price_cents"] == 12550
    assert cli_json(lab_db, capsys, "quotation", "show", "1")["total_cents"] == 12550
    assert quiet(capsys, run_cli(lab_db, "quotation", "send", "1", "--actor", "alice")) == 0
    accepted = cli_json(
        lab_db,
        capsys,
        "quotation",
        "accept",
        "1",
        "--actor",
        "alice",
        "--received-on",
        "2026-12-10",
    )
    assert accepted["job_codes"] == ["Q-1-1"]
    assert cli_json(lab_db, capsys, "job", "show", "1")["code"] == "Q-1-1"
    listed = cli_json(lab_db, capsys, "quotation", "list", "--status", "accepted")
    assert [item["code"] for item in listed] == ["Q-1"]
    assert run_cli(lab_db, "quotation", "expire", "--actor", "alice", "--as-of", "2027-02-01") == 0
    assert "expired 0" in capsys.readouterr().out
