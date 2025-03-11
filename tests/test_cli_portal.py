"""Portal pack CLI."""

from pathlib import Path

import pytest

from helpers import captured_json, drain, run_cli, seed_lab_cli


def test_portal_pack_via_cli(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    seed_lab_cli(db)
    drain(capsys)
    pack = ["portal", "pack", "--customer", "1", "--as-of", "2026-12-25", "--json"]
    assert run_cli(db, *pack) == 0
    payload = captured_json(capsys)
    assert payload["summary"]["instruments_total"] == 1
    assert payload["instruments"][0]["code"] == "CAL-1"
    assert run_cli(db, "portal", "pack", "--customer", "1", "--as-of", "2026-12-25") == 0
    text = capsys.readouterr().out
    assert "Calibration summary" in text
    assert "CAL-1" in text
