"""Snapshot CLI: capture, list, show, compare."""

from pathlib import Path

import pytest

from helpers import captured_json, drain, run_cli, seed_lab_cli


def test_snapshot_flow_via_cli(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    seed_lab_cli(db)
    drain(capsys)
    capture = [
        "snapshot",
        "capture",
        "--actor",
        "alice",
        "--code",
        "SNAP-CLI",
        "--kind",
        "operations",
        "--as-of",
        "2026-12-25",
        "--json",
    ]
    assert run_cli(db, *capture) == 0
    payload = captured_json(capsys)
    assert payload["code"] == "SNAP-CLI"
    assert "overdue_jobs" in payload["payload"]
    assert run_cli(db, "snapshot", "list", "--kind", "operations", "--json") == 0
    assert [row["code"] for row in captured_json(capsys)] == ["SNAP-CLI"]
    assert run_cli(db, "snapshot", "show", "1", "--json") == 0
    assert captured_json(capsys)["kind"] == "operations"
    second = [
        "snapshot",
        "capture",
        "--actor",
        "alice",
        "--code",
        "SNAP-CLI-2",
        "--kind",
        "operations",
        "--as-of",
        "2027-01-25",
        "--json",
    ]
    assert run_cli(db, *second) == 0
    drain(capsys)
    compare = ["snapshot", "compare", "--before", "1", "--after", "2", "--json"]
    assert run_cli(db, *compare) == 0
    deltas = {row["key"]: row for row in captured_json(capsys)}
    assert "overdue_jobs" in deltas
    assert deltas["overdue_jobs"]["change"] == (
        deltas["overdue_jobs"]["after"] - deltas["overdue_jobs"]["before"]
    )
