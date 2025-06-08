"""Schedule forecast CLI."""

from pathlib import Path

import pytest

from helpers import cli_json, seeded_cli


def test_schedule_forecast_via_cli(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    seeded_cli(db, capsys)
    rows = cli_json(db, capsys, "schedule", "forecast", "--as-of", "2026-12-25", "--weeks", "4")
    assert len(rows) == 4
    assert all("week_start" in row for row in rows)
