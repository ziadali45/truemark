"""Currency CLI: set rate, list, convert, outstanding."""

from pathlib import Path

import pytest

from helpers import captured_json, drain, run_cli, seed_lab_cli


def test_currency_flow_via_cli(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    seed_lab_cli(db)
    drain(capsys)
    record = [
        "currency",
        "set-rate",
        "--actor",
        "alice",
        "--from-currency",
        "USD",
        "--to-currency",
        "EGP",
        "--rate",
        "48.5",
        "--on",
        "2026-12-01",
        "--json",
    ]
    assert run_cli(db, *record) == 0
    assert captured_json(capsys)["rate"] == "48.5"
    assert run_cli(db, "currency", "list", "--json") == 0
    assert len(captured_json(capsys)) == 1
    convert = [
        "currency",
        "convert",
        "--amount-cents",
        "10000",
        "--from-currency",
        "USD",
        "--to-currency",
        "EGP",
        "--as-of",
        "2026-12-15",
        "--json",
    ]
    assert run_cli(db, *convert) == 0
    assert captured_json(capsys)["converted_cents"] == 485000
    outstanding = ["currency", "outstanding", "--base", "EGP", "--as-of", "2026-12-15", "--json"]
    assert run_cli(db, *outstanding) == 0
    assert captured_json(capsys) == []
