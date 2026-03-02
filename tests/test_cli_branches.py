"""Branch CLI through the real entry point, JSON and exit codes."""

from pathlib import Path

import pytest

from helpers import cli_exit, cli_json


def dispatch_args(to_branch: str) -> list[str]:
    args = ["transfer", "dispatch", "--actor", "alice", "--code", "TR-1"]
    args += ["--standard", "1", "--from-branch", "1", "--to-branch", to_branch]
    args += ["--dispatched-on", "2026-12-20"]
    return args


def test_branch_create_list_show_and_summary(
    lab_db: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    created = cli_json(
        lab_db,
        capsys,
        "branch",
        "create",
        "--actor",
        "alice",
        "--code",
        "CAI-1",
        "--name",
        "Cairo",
        "--city",
        "Cairo",
    )
    assert created["code"] == "CAI-1" and created["active"] is True
    assert [b["code"] for b in cli_json(lab_db, capsys, "branch", "list")] == ["CAI-1"]
    assert cli_json(lab_db, capsys, "branch", "show", "1")["name"] == "Cairo"
    assigned = cli_json(
        lab_db, capsys, "branch", "assign-technician", "1", "--actor", "alice", "--branch", "1"
    )
    assert assigned["branch_code"] == "CAI-1"
    summary = cli_json(lab_db, capsys, "branch", "summary", "1", "--as-of", "2026-12-16")
    assert summary["technicians"] == 1 and summary["open_jobs"] == 0
    consolidation = cli_json(lab_db, capsys, "branch", "consolidation", "--as-of", "2026-12-16")
    assert [r["branch_code"] for r in consolidation] == ["CAI-1", "UNSCOPED"]


def test_transfer_dispatch_receive_via_cli(
    lab_db: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    cli_exit(
        lab_db, capsys, "branch", "create", "--actor", "alice", "--code", "CAI-1", "--name", "Cairo"
    )
    cli_exit(
        lab_db, capsys, "branch", "create", "--actor", "alice", "--code", "ALX-1", "--name", "Alex"
    )
    assert cli_json(lab_db, capsys, *dispatch_args("2"))["status"] == "in_transit"
    listed = cli_json(lab_db, capsys, "transfer", "list", "--status", "in_transit")
    assert [t["code"] for t in listed] == ["TR-1"]
    overdue = cli_json(lab_db, capsys, "branch", "overdue-transfers", "--as-of", "2026-12-27")
    assert overdue[0]["entity_code"] == "STD-1" and overdue[0]["days_in_transit"] == 7
    received = cli_json(
        lab_db, capsys, "transfer", "receive", "1", "--actor", "bob", "--received-on", "2026-12-27"
    )
    assert received["status"] == "received"
    # Receiving again is a negative answer: exit 1.
    again = cli_exit(
        lab_db, capsys, "transfer", "receive", "1", "--actor", "bob", "--received-on", "2026-12-28"
    )
    assert again == 1


def test_branch_cli_errors(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli_exit(lab_db, capsys, "branch", "show", "99") == 2
    bad = cli_exit(
        lab_db,
        capsys,
        "branch",
        "create",
        "--actor",
        "alice",
        "--code",
        "bad code",
        "--name",
        "Bad",
    )
    assert bad == 2
    assert cli_exit(lab_db, capsys, *dispatch_args("1")) == 2
