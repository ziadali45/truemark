"""Customer feedback CLI flow."""

from pathlib import Path

import pytest

from helpers import cli_json, seeded_cli


def test_feedback_flow_via_cli(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    seeded_cli(db, capsys)
    recorded = cli_json(
        db,
        capsys,
        "feedback",
        "record",
        "--actor",
        "alice",
        "--customer",
        "1",
        "--on",
        "2026-12-10",
        "--channel",
        "survey",
        "--score",
        "5",
        "--comment",
        "Fast turnaround",
    )
    assert recorded["score"] == 5
    listed = cli_json(db, capsys, "feedback", "list", "--status", "open")
    assert len(listed) == 1
    summary = cli_json(
        db, capsys, "feedback", "summary", "--since", "2026-12-01", "--until", "2026-12-31"
    )
    assert summary["average_score"] == "5"
    closed = cli_json(
        db, capsys, "feedback", "status", "1", "--actor", "alice", "--status", "closed"
    )
    assert closed["status"] == "closed"
