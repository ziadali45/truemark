"""Currency CLI: set rate, list, convert, outstanding."""

from pathlib import Path

import pytest

from helpers import cli_json


def test_currency_flow_via_cli(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    rate_argv = (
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
    recorded = cli_json(lab_db, capsys, *rate_argv)
    assert recorded["rate"] == "48.5"
    assert len(cli_json(lab_db, capsys, "currency", "list")) == 1
    convert_argv = (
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
    converted = cli_json(lab_db, capsys, *convert_argv)
    assert converted["converted_cents"] == 485000
    outstanding_argv = ("currency", "outstanding", "--base", "EGP", "--as-of", "2026-12-15")
    outstanding = cli_json(lab_db, capsys, *outstanding_argv)
    assert outstanding == []
