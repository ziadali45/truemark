"""Readiness CLI leaves through the real entry point."""

from pathlib import Path

import pytest

from helpers import cli_json, command_json, run_command
from test_readiness import REQUIRED_KEYS as REQUIRED

OPEN = (
    "readiness open --actor alice --code RDY-CLI --accrediting-body Council"
    " --owner sam --opened-on 2027-01-05 --audit-on 2027-03-01"
)


def _complete(lab_db: Path, capsys: pytest.CaptureFixture[str], key: str) -> None:
    command_json(
        lab_db,
        capsys,
        f"readiness complete 1 --actor alice --on 2027-02-01"
        f" --item-key {key} --evidence file-{key}",
    )


def test_readiness_cli_flow(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    opened = command_json(lab_db, capsys, OPEN)
    assert opened["status"] == "open" and opened["owner"] == "sam"
    items = cli_json(lab_db, capsys, "readiness", "items", "1")
    assert len(items) == 8
    blockers = cli_json(lab_db, capsys, "readiness", "blockers", "1")
    assert [row["item_key"] for row in blockers] == list(REQUIRED)
    early, _out = run_command(
        lab_db, capsys, "readiness close 1 --actor alice --on 2027-02-10 --note ready"
    )
    assert early == 1
    for key in REQUIRED:
        _complete(lab_db, capsys, key)
    score = cli_json(lab_db, capsys, "readiness", "score", "1")
    assert score["score_pct"] == 100 and score["blockers"] == []
    waived = command_json(
        lab_db,
        capsys,
        "readiness waive 1 --actor alice --on 2027-02-05"
        " --item-key management-review --reason april-cycle",
    )
    assert waived["status"] == "waived"
    closed = command_json(
        lab_db, capsys, "readiness close 1 --actor alice --on 2027-02-15 --note pack-complete"
    )
    assert closed["status"] == "ready"
    shown = cli_json(lab_db, capsys, "readiness", "show", "1")
    assert shown["code"] == "RDY-CLI"
    listed = cli_json(lab_db, capsys, "readiness", "list", "--status", "ready")
    assert [row["code"] for row in listed] == ["RDY-CLI"]


def test_readiness_register_leaves(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    command_json(lab_db, capsys, OPEN)
    overdue = cli_json(lab_db, capsys, "readiness", "overdue", "--as-of", "2027-03-11")
    assert overdue[0]["code"] == "RDY-CLI" and overdue[0]["days_overdue"] == 10
    summary = cli_json(lab_db, capsys, "readiness", "summary", "--as-of", "2027-03-11")
    assert summary["open_checklists"] == 1 and summary["pending_required_items"] == 6
    owners = cli_json(lab_db, capsys, "readiness", "owners")
    assert owners[0]["owner"] == "sam" and owners[0]["pending_required"] == 6
    categories = cli_json(lab_db, capsys, "readiness", "categories")
    assert categories[0]["category"] == "scope" and categories[0]["pending_required"] == 2
    cancelled = command_json(
        lab_db, capsys, "readiness cancel 1 --actor alice --on 2027-03-12 --note postponed"
    )
    assert cancelled["status"] == "cancelled"
    assert cli_json(lab_db, capsys, "readiness", "overdue", "--as-of", "2027-03-20") == []
