"""Customer feedback CLI flow."""

from pathlib import Path

import pytest

from helpers import cli_json


def test_feedback_flow_via_cli(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    record_argv = (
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
    recorded = cli_json(lab_db, capsys, *record_argv)
    assert recorded["score"] == 5
    listed = cli_json(lab_db, capsys, "feedback", "list", "--status", "open")
    assert len(listed) == 1
    summary_argv = ("feedback", "summary", "--since", "2026-12-01", "--until", "2026-12-31")
    summary = cli_json(lab_db, capsys, *summary_argv)
    assert summary["average_score"] == "5"
    close_argv = ("feedback", "status", "1", "--actor", "alice", "--status", "closed")
    closed = cli_json(lab_db, capsys, *close_argv)
    assert closed["status"] == "closed"
