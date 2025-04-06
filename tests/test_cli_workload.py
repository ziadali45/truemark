"""Schedule forecast CLI."""

from pathlib import Path

import pytest

from helpers import captured_json, drain, run_cli, seed_lab_cli


def test_schedule_forecast_via_cli(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    seed_lab_cli(db)
    drain(capsys)
    forecast = ["schedule", "forecast", "--as-of", "2026-12-25", "--weeks", "4", "--json"]
    assert run_cli(db, *forecast) == 0
    rows = captured_json(capsys)
    assert len(rows) == 4
    assert all("week_start" in row for row in rows)
