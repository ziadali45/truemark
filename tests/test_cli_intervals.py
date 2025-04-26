"""Interval review commands through the CLI."""

from pathlib import Path

import pytest

from helpers import cli_json


def test_interval_review_flow(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    review = cli_json(
        lab_db,
        capsys,
        "interval",
        "review",
        "--actor",
        "alice",
        "--code",
        "IR-1",
        "--instrument",
        "1",
        "--on",
        "2026-12-20",
    )
    assert review["decision"] == "pending"
    decided = cli_json(
        lab_db,
        capsys,
        "interval",
        "decide",
        "1",
        "--actor",
        "alice",
        "--decision",
        "rejected",
        "--on",
        "2026-12-21",
    )
    assert decided["decision"] == "rejected"
    rows = cli_json(lab_db, capsys, "interval", "list", "--instrument", "1")
    assert [row["code"] for row in rows] == ["IR-1"]
    history = cli_json(lab_db, capsys, "interval", "history", "1")
    assert history["reviews"] == 1
    assert history["rejected"] == 1
