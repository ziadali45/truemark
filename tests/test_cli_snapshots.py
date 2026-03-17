"""Snapshot CLI: capture, list, show, compare."""

from pathlib import Path

import pytest

from helpers import cli_json


def capture(lab_db: Path, capsys: pytest.CaptureFixture[str], code: str, as_of: str) -> dict:
    argv = (
        "snapshot",
        "capture",
        "--actor",
        "alice",
        "--code",
        code,
        "--kind",
        "operations",
        "--as-of",
        as_of,
    )
    return cli_json(lab_db, capsys, *argv)


def test_snapshot_flow_via_cli(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    payload = capture(lab_db, capsys, "SNAP-CLI", "2026-12-25")
    assert payload["code"] == "SNAP-CLI"
    assert "overdue_jobs" in payload["payload"]
    rows = cli_json(lab_db, capsys, "snapshot", "list", "--kind", "operations")
    assert [row["code"] for row in rows] == ["SNAP-CLI"]
    assert cli_json(lab_db, capsys, "snapshot", "show", "1")["kind"] == "operations"
    capture(lab_db, capsys, "SNAP-CLI-2", "2027-01-25")
    compare_argv = ("snapshot", "compare", "--before", "1", "--after", "2")
    deltas = {row["key"]: row for row in cli_json(lab_db, capsys, *compare_argv)}
    assert "overdue_jobs" in deltas
    assert deltas["overdue_jobs"]["change"] == (
        deltas["overdue_jobs"]["after"] - deltas["overdue_jobs"]["before"]
    )
