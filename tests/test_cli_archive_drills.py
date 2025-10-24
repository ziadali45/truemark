"""CLI flow for archive search and restore drills."""

from pathlib import Path

import pytest

from helpers import command_json as _json
from helpers import run_command


def test_archive_drill_cli_flow(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run_command(db, capsys, "init")[0] == 0
    batch = _json(
        db,
        capsys,
        "retention archive-assess --actor alice --code ARC-CLI"
        " --record-type invoices --as-of 2040-01-01 --note 'invoices 2020'",
    )
    _json(db, capsys, f"retention archive-approve {batch['id']} --actor bob")
    _json(
        db,
        capsys,
        f"retention archive-complete {batch['id']} --actor bob --on 2040-01-02 --archived 0",
    )
    found = _json(db, capsys, "retention archive-search --query 'invoices 2020'")
    assert [row["code"] for row in found] == ["ARC-CLI"]
    drill = _json(
        db,
        capsys,
        "retention drill-schedule --actor alice --code DRILL-CLI"
        f" --batch {batch['id']} --scope 'full restore' --on 2040-02-01 --due-on 2040-02-10",
    )
    assert drill["status"] == "scheduled"
    overdue = _json(db, capsys, "retention drills-overdue --as-of 2040-02-20")
    assert [(row["code"], row["days_overdue"]) for row in overdue] == [("DRILL-CLI", 10)]
    done = _json(
        db,
        capsys,
        f"retention drill-complete {drill['id']} --actor bob --on 2040-02-20"
        " --duration-minutes 30 --records-checked 25 --checksum-verified",
    )
    assert done["status"] == "passed"
    listed = _json(db, capsys, "retention drills --status passed")
    assert [row["code"] for row in listed] == ["DRILL-CLI"]
    summary = _json(db, capsys, "retention drill-summary")
    assert summary["total_drills"] == 1
    assert summary["completed_batches_never_drilled"] == 0
