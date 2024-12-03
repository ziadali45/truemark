"""CLI quotation flow: create, price, send, accept."""

from pathlib import Path

import pytest

from helpers import captured_json, run_cli, seed_lab_cli


def test_quotation_cli_flow(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    seed_lab_cli(db)
    capsys.readouterr()
    assert (
        run_cli(
            db,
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
            "--json",
        )
        == 0
    )
    assert captured_json(capsys)["status"] == "draft"
    assert (
        run_cli(
            db,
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
            "--json",
        )
        == 0
    )
    assert captured_json(capsys)["unit_price_cents"] == 12550
    assert run_cli(db, "quotation", "show", "1", "--json") == 0
    assert captured_json(capsys)["total_cents"] == 12550
    assert run_cli(db, "quotation", "send", "1", "--actor", "alice") == 0
    capsys.readouterr()
    assert (
        run_cli(
            db,
            "quotation",
            "accept",
            "1",
            "--actor",
            "alice",
            "--received-on",
            "2026-12-10",
            "--json",
        )
        == 0
    )
    payload = captured_json(capsys)
    assert payload["job_codes"] == ["Q-1-1"]
    assert run_cli(db, "job", "show", "1", "--json") == 0
    assert captured_json(capsys)["code"] == "Q-1-1"
    assert run_cli(db, "quotation", "list", "--status", "accepted", "--json") == 0
    assert [item["code"] for item in captured_json(capsys)] == ["Q-1"]
    assert run_cli(db, "quotation", "expire", "--actor", "alice", "--as-of", "2027-02-01") == 0
    assert "expired 0" in capsys.readouterr().out
