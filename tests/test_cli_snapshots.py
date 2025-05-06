"""Snapshot CLI: capture, list, show, compare."""

from pathlib import Path

import pytest

from helpers import cli_json, seeded_cli


def capture(db: Path, capsys: pytest.CaptureFixture[str], code: str, as_of: str) -> dict:
    return cli_json(
        db,
        capsys,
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


def test_snapshot_flow_via_cli(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    seeded_cli(db, capsys)
    payload = capture(db, capsys, "SNAP-CLI", "2026-12-25")
    assert payload["code"] == "SNAP-CLI"
    assert "overdue_jobs" in payload["payload"]
    rows = cli_json(db, capsys, "snapshot", "list", "--kind", "operations")
    assert [row["code"] for row in rows] == ["SNAP-CLI"]
    assert cli_json(db, capsys, "snapshot", "show", "1")["kind"] == "operations"
    capture(db, capsys, "SNAP-CLI-2", "2027-01-25")
    deltas = {
        row["key"]: row
        for row in cli_json(db, capsys, "snapshot", "compare", "--before", "1", "--after", "2")
    }
    assert "overdue_jobs" in deltas
    assert deltas["overdue_jobs"]["change"] == (
        deltas["overdue_jobs"]["after"] - deltas["overdue_jobs"]["before"]
    )
