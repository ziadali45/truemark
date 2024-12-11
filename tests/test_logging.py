"""Structured operational logging."""

import json
from pathlib import Path

import pytest

from helpers import run_cli
from truemark import logsetup
from truemark.errors import ValidationError


def test_parse_level() -> None:
    assert logsetup.parse_level("info") == "INFO"
    with pytest.raises(ValidationError):
        logsetup.parse_level("chatty")


def test_log_file_receives_json_lines(lab_db: Path, tmp_path: Path) -> None:
    log_file = tmp_path / "truemark.log"
    code = run_cli(
        lab_db,
        "--log-level",
        "INFO",
        "--log-file",
        str(log_file),
        "customer",
        "list",
    )
    assert code == 0
    entries = [json.loads(line) for line in log_file.read_text(encoding="utf-8").splitlines()]
    messages = [entry["message"] for entry in entries]
    assert messages == ["command started", "command finished"]
    assert entries[0]["command"] == "customer list"
    assert entries[0]["level"] == "INFO"
    assert "duration_ms" in entries[1]


def test_default_level_keeps_stderr_quiet(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run_cli(lab_db, "customer", "list") == 0
    captured = capsys.readouterr()
    assert "command started" not in captured.err


def test_bad_log_level_refused(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run_cli(lab_db, "--log-level", "chatty", "customer", "list") == 2
    assert "log level" in capsys.readouterr().err
