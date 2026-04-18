"""Roster CLI: holidays, leave and availability."""

from pathlib import Path

import pytest

from helpers import cli_exit, cli_json


def test_roster_cli_flow(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    holiday = cli_json(
        lab_db,
        capsys,
        "roster",
        "holiday",
        "--actor",
        "alice",
        "--on",
        "2026-12-25",
        "--name",
        "Lab closure",
    )
    assert holiday["name"] == "Lab closure"
    holidays = cli_json(lab_db, capsys, "roster", "holidays", "--year", "2026")
    assert [row["holiday_on"] for row in holidays] == ["2026-12-25"]
    leave = cli_json(
        lab_db,
        capsys,
        "roster",
        "leave-request",
        "--actor",
        "alice",
        "--code",
        "LV-1",
        "--technician",
        "1",
        "--kind",
        "annual",
        "--starts-on",
        "2026-12-21",
        "--ends-on",
        "2026-12-23",
    )
    assert leave["status"] == "requested"
    decided = cli_json(
        lab_db, capsys, "roster", "leave-decide", "1", "--actor", "bob", "--decision", "approved"
    )
    assert decided["status"] == "approved"
    listed = cli_json(lab_db, capsys, "roster", "leave-list", "--status", "approved")
    assert [row["code"] for row in listed] == ["LV-1"]
    check = cli_json(
        lab_db, capsys, "roster", "availability", "--technician", "1", "--as-of", "2026-12-22"
    )
    assert check["available"] is False and check["reason"] == "leave LV-1"
    assert cli_json(lab_db, capsys, "roster", "available", "--as-of", "2026-12-22") == []
    minutes = cli_json(
        lab_db,
        capsys,
        "roster",
        "minutes",
        "--technician",
        "1",
        "--starts-on",
        "2026-12-21",
        "--ends-on",
        "2026-12-25",
    )
    assert minutes["available_minutes"] == 480
    assert (
        cli_exit(
            lab_db,
            capsys,
            "roster",
            "leave-decide",
            "1",
            "--actor",
            "bob",
            "--decision",
            "approved",
        )
        == 1
    )
