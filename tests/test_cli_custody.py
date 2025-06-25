"""CLI custody and shipping label commands."""

from pathlib import Path

import pytest

from helpers import cli_exit, cli_json, run_cli, seeded_cli


def test_custody_cli_flow(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    seeded_cli(db, capsys)
    checked = cli_json(
        db,
        capsys,
        "instrument",
        "check-in",
        "1",
        "--actor",
        "alice",
        "--on",
        "2026-12-10",
        "--condition",
        "worn",
        "--expected-return",
        "2026-12-17",
    )
    assert checked["location"] == "lab"
    assert cli_json(db, capsys, "instrument", "custody", "1")["event_type"] == "check_in"
    overdue = cli_json(db, capsys, "instrument", "overdue", "--as-of", "2026-12-20")
    assert overdue[0]["days_overdue"] == 3
    transferred = cli_exit(
        db,
        capsys,
        "instrument",
        "transfer",
        "1",
        "--actor",
        "alice",
        "--on",
        "2026-12-12",
        "--location",
        "bench-2",
    )
    assert transferred == 0
    history = cli_json(db, capsys, "instrument", "history", "1")
    assert [event["event_type"] for event in history] == ["check_in", "transfer"]
    label = cli_json(db, capsys, "instrument", "label", "1")
    assert label["instrument_code"] == "CAL-1"
    assert label["customer_code"] == "ACME"
    assert (
        cli_exit(
            db, capsys, "instrument", "check-out", "1", "--actor", "alice", "--on", "2026-12-16"
        )
        == 0
    )
    assert cli_json(db, capsys, "instrument", "overdue", "--as-of", "2026-12-20") == []
    assert run_cli(db, "instrument", "labels", "--as-of", "2026-12-20", "--csv") == 0
    assert capsys.readouterr().out.startswith("customer_code,customer_name")


def test_custody_without_events_is_not_found(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    seeded_cli(db, capsys)
    assert run_cli(db, "instrument", "custody", "1") == 2
    assert "no custody events" in capsys.readouterr().err
