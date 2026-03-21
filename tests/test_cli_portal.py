"""Portal pack CLI."""

from pathlib import Path

import pytest

from helpers import cli_json, run_cli


def test_portal_pack_via_cli(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    pack_argv = ("portal", "pack", "--customer", "1", "--as-of", "2026-12-25")
    payload = cli_json(lab_db, capsys, *pack_argv)
    assert payload["summary"]["instruments_total"] == 1
    assert payload["instruments"][0]["code"] == "CAL-1"
    assert run_cli(lab_db, *pack_argv) == 0
    text = capsys.readouterr().out
    assert "Calibration summary" in text
    assert "CAL-1" in text
