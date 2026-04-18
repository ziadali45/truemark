"""Budget improvement CLI leaves through the real entry point."""

from pathlib import Path
from typing import Any

import pytest

from helpers import cli_exit, cli_json, command_json, create_procedure_cli, quiet, run_command


def _budgeted(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert quiet(capsys, create_procedure_cli(lab_db)) == 0
    command_json(
        lab_db,
        capsys,
        "procedure add-component --actor alice --procedure 1 --name repeatability"
        " --kind type_a --distribution normal --estimate 0.03 --degrees-of-freedom 9",
    )
    command_json(
        lab_db,
        capsys,
        "procedure add-component --actor alice --procedure 1 --name resolution"
        " --kind type_b --distribution rectangular --estimate 0.04",
    )


def _open(lab_db: Path, capsys: pytest.CaptureFixture[str], code: str = "IMP-CLI") -> Any:
    return command_json(
        lab_db,
        capsys,
        f"procedure improvement-open --actor alice --procedure 1 --code {code}"
        " --component repeatability --owner sam --target 0.015"
        " --opened-on 2026-12-20 --due-on 2027-03-31",
    )


def test_improvement_cli_flow(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _budgeted(lab_db, capsys)
    opened = _open(lab_db, capsys)
    assert opened["status"] == "open"
    assert opened["baseline_estimate"] == "0.03"
    assert float(opened["baseline_share_pct"]) > 60
    shown = cli_json(lab_db, capsys, "procedure", "improvement-show", "1")
    assert shown["code"] == "IMP-CLI" and shown["owner"] == "sam"
    progress = command_json(
        lab_db,
        capsys,
        "procedure improvement-progress 1 --actor sam --on 2027-01-15 --note fixture-ordered",
    )
    assert progress["component_estimate"] == "0.03"
    position = cli_json(lab_db, capsys, "procedure", "improvement-position", "1")
    assert position["updates"] == 1 and float(position["achieved_pct"]) == 0
    updates = cli_json(lab_db, capsys, "procedure", "improvement-updates", "1")
    assert [row["recorded_by"] for row in updates] == ["sam"]
    # Completion is refused while the live estimate is above target.
    refused, _out = run_command(
        lab_db,
        capsys,
        "procedure improvement-complete 1 --actor sam --on 2027-01-20 --note done",
    )
    assert refused == 1
    listed = cli_json(lab_db, capsys, "procedure", "improvements", "--status", "in_progress")
    assert [row["code"] for row in listed] == ["IMP-CLI"]
    dominant = cli_json(lab_db, capsys, "procedure", "improvement-dominant")
    assert [row["code"] for row in dominant] == ["IMP-CLI"]
    summary = cli_json(lab_db, capsys, "procedure", "improvement-summary", "--as-of", "2027-04-15")
    assert summary["in_progress_count"] == 1 and summary["overdue_count"] == 1
    overdue = cli_json(lab_db, capsys, "procedure", "improvement-overdue", "--as-of", "2027-04-15")
    assert overdue[0]["code"] == "IMP-CLI" and overdue[0]["days_overdue"] == 15
    abandoned = command_json(
        lab_db,
        capsys,
        "procedure improvement-abandon 1 --actor alice --on 2027-04-16 --note superseded",
    )
    assert abandoned["status"] == "abandoned"
    assert cli_json(lab_db, capsys, "procedure", "improvements", "--status", "open") == []


def test_improvement_cli_refusals(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _budgeted(lab_db, capsys)
    _open(lab_db, capsys)
    duplicate, _out = run_command(
        lab_db,
        capsys,
        "procedure improvement-open --actor alice --procedure 1 --code IMP-2"
        " --component repeatability --owner lee --target 0.01"
        " --opened-on 2026-12-21 --due-on 2027-03-31",
    )
    assert duplicate == 1
    missing = cli_exit(lab_db, capsys, "procedure", "improvement-show", "99")
    assert missing == 2
    bad_status = cli_exit(lab_db, capsys, "procedure", "improvements", "--status", "pending")
    assert bad_status == 2


def test_improvement_owner_and_stale_leaves(
    lab_db: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _budgeted(lab_db, capsys)
    _open(lab_db, capsys)
    owners = cli_json(lab_db, capsys, "procedure", "improvement-owners", "--as-of", "2027-02-15")
    assert owners[0]["owner"] == "sam" and owners[0]["open_count"] == 1
    stale = cli_json(lab_db, capsys, "procedure", "improvement-stale", "--as-of", "2027-02-15")
    assert [row["code"] for row in stale] == ["IMP-CLI"]
    assert stale[0]["days_since_update"] == 57
    fresh = cli_json(lab_db, capsys, "procedure", "improvement-stale", "--as-of", "2027-01-05")
    assert fresh == []
