"""Guarded public lookup CLI leaves through the real entry point."""

from pathlib import Path
from typing import Any

import pytest

from helpers import cli_exit, cli_json, command_json, issue_certificate_cli, quiet, run_command
from test_cli_certificates import complete_job

NOW = "2026-12-20T10:00:00"


def _certified(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    quiet(capsys, complete_job(lab_db))
    assert quiet(capsys, issue_certificate_cli(lab_db)) == 0


def _lookup(
    lab_db: Path, capsys: pytest.CaptureFixture[str], number: str, now: str = NOW
) -> tuple[int, str]:
    return run_command(
        lab_db,
        capsys,
        f"certificate guarded-lookup --source 203.0.113.7 --number {number}"
        f" --now {now} --limit 2 --window-minutes 60",
    )


def test_guarded_lookup_limit_and_reset(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _certified(lab_db, capsys)
    found = command_json(
        lab_db,
        capsys,
        f"certificate guarded-lookup --source 203.0.113.7 --number CERT-1 --now {NOW} --limit 2",
    )
    assert found["number"] == "CERT-1" and found["verdict"] == "in_force"
    missing, _out = _lookup(lab_db, capsys, "CERT-X", "2026-12-20T10:05:00")
    assert missing == 2
    blocked, _out = _lookup(lab_db, capsys, "CERT-1", "2026-12-20T10:10:00")
    assert blocked == 1
    sources = command_json(
        lab_db, capsys, "certificate lookup-sources --now 2026-12-20T10:15:00 --limit 2"
    )
    assert sources[0]["source_key"] == "203.0.113.7"
    assert sources[0]["attempts_in_window"] == 2
    assert sources[0]["unknown_in_window"] == 1
    assert sources[0]["blocked_in_window"] == 1
    assert sources[0]["blocked"] is True
    attempts = cli_json(lab_db, capsys, "certificate", "lookup-attempts", "--source", "203.0.113.7")
    assert [row["outcome"] for row in attempts] == ["blocked", "not_found", "found"]
    blocked_only = cli_json(
        lab_db, capsys, "certificate", "lookup-attempts", "--outcome", "blocked"
    )
    assert len(blocked_only) == 1
    reset = command_json(
        lab_db,
        capsys,
        "certificate lookup-reset --actor alice --source 203.0.113.7"
        " --now 2026-12-20T10:20:00 --reason shared-nat",
    )
    assert reset["reset_by"] == "alice" and reset["reason"] == "shared-nat"
    resets = cli_json(lab_db, capsys, "certificate", "lookup-resets")
    assert [row["source_key"] for row in resets] == ["203.0.113.7"]
    after, _out = _lookup(lab_db, capsys, "CERT-1", "2026-12-20T10:25:00")
    assert after == 0
    history = cli_json(lab_db, capsys, "certificate", "lookup-attempts")
    assert len(history) == 4  # the reset kept every attempt on record


def test_guarded_lookup_refusals(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _certified(lab_db, capsys)
    bad_window, _out = run_command(
        lab_db,
        capsys,
        f"certificate guarded-lookup --source s1 --number CERT-1 --now {NOW} --window-minutes 2000",
    )
    assert bad_window == 2
    bad_moment, _out = run_command(
        lab_db,
        capsys,
        "certificate guarded-lookup --source s1 --number CERT-1 --now not-a-time",
    )
    assert bad_moment == 2
    bad_outcome = cli_exit(lab_db, capsys, "certificate", "lookup-attempts", "--outcome", "maybe")
    assert bad_outcome == 2
    empty: Any = cli_json(lab_db, capsys, "certificate", "lookup-sources", "--now", NOW)
    assert empty == []
