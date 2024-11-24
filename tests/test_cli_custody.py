"""CLI custody and shipping label commands."""

from pathlib import Path

import pytest

from helpers import captured_json, run_cli, seed_lab_cli


def test_custody_cli_flow(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    seed_lab_cli(db)
    capsys.readouterr()
    assert (
        run_cli(
            db,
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
            "--json",
        )
        == 0
    )
    assert captured_json(capsys)["location"] == "lab"
    assert run_cli(db, "instrument", "custody", "1", "--json") == 0
    assert captured_json(capsys)["event_type"] == "check_in"
    assert run_cli(db, "instrument", "overdue", "--as-of", "2026-12-20", "--json") == 0
    overdue = captured_json(capsys)
    assert overdue[0]["days_overdue"] == 3
    assert (
        run_cli(
            db,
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
        == 0
    )
    capsys.readouterr()
    assert run_cli(db, "instrument", "history", "1", "--json") == 0
    assert [event["event_type"] for event in captured_json(capsys)] == ["check_in", "transfer"]
    assert run_cli(db, "instrument", "label", "1", "--json") == 0
    label = captured_json(capsys)
    assert label["instrument_code"] == "CAL-1"
    assert label["customer_code"] == "ACME"
    assert (
        run_cli(db, "instrument", "check-out", "1", "--actor", "alice", "--on", "2026-12-16") == 0
    )
    capsys.readouterr()
    assert run_cli(db, "instrument", "overdue", "--as-of", "2026-12-20", "--json") == 0
    assert captured_json(capsys) == []
    assert run_cli(db, "instrument", "labels", "--as-of", "2026-12-20", "--csv") == 0
    assert capsys.readouterr().out.startswith("customer_code,customer_name")


def test_custody_without_events_is_not_found(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    seed_lab_cli(db)
    capsys.readouterr()
    assert run_cli(db, "instrument", "custody", "1") == 2
    assert "no custody events" in capsys.readouterr().err
