"""Metrics commands through the real CLI."""

from pathlib import Path

import pytest

from helpers import cli_json, drain, run_cli, seeded_cli


def test_metrics_show_and_series(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    payload = cli_json(lab_db, capsys, "metrics", "show", "--as-of", "2026-12-25")
    assert payload["as_of"] == "2026-12-25"
    assert payload["schema_version"] >= 43
    assert payload["series"] >= 1
    rows = cli_json(lab_db, capsys, "metrics", "series", "--as-of", "2026-12-25")
    names = {row["name"] for row in rows}
    assert "truemark_overdue_instruments" in names
    assert "truemark_open_nonconformances" in names


def test_metrics_prometheus_text(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    seeded_cli(db, capsys)
    assert run_cli(db, "metrics", "prometheus", "--as-of", "2026-12-25") == 0
    out = capsys.readouterr().out
    assert "truemark_schema_version" in out
    assert "truemark_audit_entries{" in out
    assert run_cli(db, "metrics", "show", "--as-of", "not-a-date") == 2
    drain(capsys)
