"""Intercomparison CLI leaves through the real entry point."""

from pathlib import Path

import pytest

from helpers import cli_exit, cli_json, command_json, run_command

OPEN = (
    "intercomparison open --actor alice --code IC-CLI --measurand length --unit mm"
    " --title Gauge-round --reference-value 25.000 --reference-uncertainty 0.004"
    " --opened-on 2026-12-01 --closes-on 2027-01-31"
)


def _result(lab_db: Path, capsys: pytest.CaptureFixture[str], participant: str, value: str) -> None:
    command_json(
        lab_db,
        capsys,
        f"intercomparison record-result 1 --actor alice --participant {participant}"
        f" --value {value} --uncertainty 0.003 --reported-on 2026-12-20",
    )


def test_intercomparison_cli_flow(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    opened = command_json(lab_db, capsys, OPEN)
    assert opened["status"] == "open" and float(opened["reference_value"]) == 25.0
    _result(lab_db, capsys, "lab-a", "25.004")
    _result(lab_db, capsys, "lab-b", "25.012")
    shown = cli_json(lab_db, capsys, "intercomparison", "show", "1")
    assert shown["code"] == "IC-CLI" and shown["measurand"] == "length"
    results = cli_json(lab_db, capsys, "intercomparison", "results", "1")
    assert [row["participant"] for row in results] == ["lab-a", "lab-b"]
    assessed = cli_json(lab_db, capsys, "intercomparison", "assessment", "1")
    assert [row["participant"] for row in assessed] == ["lab-b", "lab-a"]
    assert assessed[0]["verdict"] == "unsatisfactory"
    assert float(assessed[0]["en_number"]) == pytest.approx(2.4)
    summary = cli_json(lab_db, capsys, "intercomparison", "summary", "1")
    assert summary["participants"] == 2 and summary["satisfactory"] == 1
    listed = cli_json(lab_db, capsys, "intercomparison", "list", "--status", "open")
    assert [row["code"] for row in listed] == ["IC-CLI"]
    closed = command_json(
        lab_db,
        capsys,
        "intercomparison close 1 --actor alice --on 2027-02-01 --note all-in",
    )
    assert closed["status"] == "closed"
    assert cli_json(lab_db, capsys, "intercomparison", "list", "--status", "open") == []


def test_intercomparison_cli_refusals(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    command_json(lab_db, capsys, OPEN)
    _result(lab_db, capsys, "lab-a", "25.001")
    duplicate, _out = run_command(
        lab_db,
        capsys,
        "intercomparison record-result 1 --actor alice --participant lab-a"
        " --value 25.002 --uncertainty 0.003 --reported-on 2026-12-21",
    )
    assert duplicate == 1
    early_close, _out = run_command(
        lab_db,
        capsys,
        "intercomparison close 1 --actor alice --on 2027-01-15 --note early",
    )
    assert early_close == 1
    cancelled = command_json(
        lab_db,
        capsys,
        "intercomparison cancel 1 --actor alice --on 2027-01-20 --note artefact-damaged",
    )
    assert cancelled["status"] == "cancelled"
    missing = cli_exit(lab_db, capsys, "intercomparison", "show", "99")
    assert missing == 2
    bad_status = cli_exit(lab_db, capsys, "intercomparison", "list", "--status", "pending")
    assert bad_status == 2


def test_intercomparison_register_leaves(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    command_json(lab_db, capsys, OPEN)
    _result(lab_db, capsys, "lab-a", "25.004")
    _result(lab_db, capsys, "lab-b", "25.012")
    history = cli_json(
        lab_db, capsys, "intercomparison", "participant-history", "--participant", "lab-b"
    )
    assert [row["code"] for row in history] == ["IC-CLI"]
    assert history[0]["verdict"] == "unsatisfactory"
    overdue = cli_json(lab_db, capsys, "intercomparison", "overdue", "--as-of", "2027-02-15")
    assert overdue[0]["code"] == "IC-CLI" and overdue[0]["days_overdue"] == 15
    assert overdue[0]["participants"] == 2
    register = cli_json(
        lab_db, capsys, "intercomparison", "register-summary", "--as-of", "2027-02-15"
    )
    assert register["open_rounds"] == 1 and register["overdue_rounds"] == 1
    assert register["participants"] == 2 and register["unsatisfactory"] == 1
