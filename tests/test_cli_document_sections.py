"""Document section/diff/approval CLI leaves via the entry point."""

from pathlib import Path

import pytest

from helpers import cli_json, command_json


def _seed_document(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    created = command_json(
        db,
        capsys,
        "document create --actor alice --code SOP-CLI --title Caliper"
        " --kind procedure --owner qm --created-on 2026-01-15",
    )
    assert created["code"] == "SOP-CLI"
    command_json(
        db, capsys, "document revise 1 --actor alice --summary first --created-on 2026-02-01"
    )
    for key, body in (("scope", "covers calipers"), ("method", "three readings")):
        added = command_json(
            db,
            capsys,
            f"document section-add 1 --actor alice --section-key {key}"
            f" --title {key} --body '{body}'",
        )
        assert added["section_key"] == key


def test_document_section_cli_flow(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _seed_document(lab_db, capsys)
    rows = cli_json(lab_db, capsys, "document", "sections", "1")
    assert [row["section_key"] for row in rows] == ["scope", "method"]
    command_json(
        lab_db, capsys, "document revise 1 --actor alice --summary second --created-on 2026-03-01"
    )
    copied = command_json(lab_db, capsys, "document section-copy 2 --actor alice --from-revision 1")
    assert [row["section_key"] for row in copied] == ["scope", "method"]
    command_json(lab_db, capsys, "document section-remove 2 --actor alice --section-key method")
    diff = cli_json(
        lab_db, capsys, "document", "diff", "--from-revision", "1", "--to-revision", "2"
    )
    assert [(row["section_key"], row["change"]) for row in diff] == [("method", "removed")]
    summary = cli_json(
        lab_db, capsys, "document", "diff-summary", "--from-revision", "1", "--to-revision", "2"
    )
    assert summary["removed"] == 1 and summary["unchanged"] == 1


def test_document_approval_cli_leaves(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _seed_document(lab_db, capsys)
    command_json(
        lab_db,
        capsys,
        "document chain-start 1 --actor alice --on 2026-02-02"
        " --step reviewer:rev-a:2026-02-05 --step approver:qm:2026-02-20",
    )
    workload = cli_json(lab_db, capsys, "document", "approval-workload", "--as-of", "2026-02-10")
    assert workload[0]["assignee"] == "rev-a" and workload[0]["overdue"] == 1
    aging = cli_json(lab_db, capsys, "document", "approval-aging", "--as-of", "2026-02-10")
    assert {row["bucket"]: row["steps"] for row in aging}["1-7 days"] == 1
    summary = cli_json(lab_db, capsys, "document", "approval-summary", "--as-of", "2026-02-10")
    assert summary["open_chains"] == 1 and summary["overdue_steps"] == 1
