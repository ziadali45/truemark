"""Currency CLI: set rate, list, convert, outstanding."""

from pathlib import Path

import pytest

from helpers import cli_json, drain, seeded_cli


def test_currency_flow_via_cli(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    seeded_cli(db, capsys)
    recorded = cli_json(
        db,
        capsys,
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
    )
    assert recorded["rate"] == "48.5"
    assert len(cli_json(db, capsys, "currency", "list")) == 1
    converted = cli_json(
        db,
        capsys,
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
    )
    assert converted["converted_cents"] == 485000
    outstanding = cli_json(
        db, capsys, "currency", "outstanding", "--base", "EGP", "--as-of", "2026-12-15"
    )
    assert outstanding == []
    drain(capsys)
