"""Portal pack CLI."""

from pathlib import Path

import pytest

from helpers import cli_json, run_cli, seeded_cli


def test_portal_pack_via_cli(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    seeded_cli(db, capsys)
    payload = cli_json(db, capsys, "portal", "pack", "--customer", "1", "--as-of", "2026-12-25")
    assert payload["summary"]["instruments_total"] == 1
    assert payload["instruments"][0]["code"] == "CAL-1"
    assert run_cli(db, "portal", "pack", "--customer", "1", "--as-of", "2026-12-25") == 0
    text = capsys.readouterr().out
    assert "Calibration summary" in text
    assert "CAL-1" in text
