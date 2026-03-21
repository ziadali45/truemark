"""Schedule forecast CLI."""

from pathlib import Path

import pytest

from helpers import cli_json


def test_schedule_forecast_via_cli(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    rows = cli_json(lab_db, capsys, "schedule", "forecast", "--as-of", "2026-12-25", "--weeks", "4")
    assert len(rows) == 4
    assert all("week_start" in row for row in rows)
