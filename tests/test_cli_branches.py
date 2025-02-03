"""Branch CLI through the real entry point, JSON and exit codes."""

from pathlib import Path

import pytest

from helpers import captured_json, drain, run_cli, seed_lab_cli


def cli(db: Path, *argv: str) -> int:
    return run_cli(db, *argv)


def dispatch_args(to_branch: str, *, json: bool = False) -> list[str]:
    args = ["transfer", "dispatch", "--actor", "alice", "--code", "TR-1"]
    args += ["--standard", "1", "--from-branch", "1", "--to-branch", to_branch]
    args += ["--dispatched-on", "2026-12-20"]
    if json:
        args.append("--json")
    return args


def test_branch_create_list_show_and_summary(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    seed_lab_cli(db)
    drain(capsys)
    assert (
        cli(
            db,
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
            "--json",
        )
        == 0
    )
    created = captured_json(capsys)
    assert created["code"] == "CAI-1" and created["active"] is True
    assert cli(db, "branch", "list", "--json") == 0
    assert [b["code"] for b in captured_json(capsys)] == ["CAI-1"]
    assert cli(db, "branch", "show", "1", "--json") == 0
    assert captured_json(capsys)["name"] == "Cairo"
    assert (
        cli(db, "branch", "assign-technician", "1", "--actor", "alice", "--branch", "1", "--json")
        == 0
    )
    assert captured_json(capsys)["branch_code"] == "CAI-1"
    assert cli(db, "branch", "summary", "1", "--as-of", "2026-12-16", "--json") == 0
    summary = captured_json(capsys)
    assert summary["technicians"] == 1 and summary["open_jobs"] == 0
    assert cli(db, "branch", "consolidation", "--as-of", "2026-12-16", "--json") == 0
    assert [r["branch_code"] for r in captured_json(capsys)] == ["CAI-1", "UNSCOPED"]


def test_transfer_dispatch_receive_via_cli(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    seed_lab_cli(db)
    cli(db, "branch", "create", "--actor", "alice", "--code", "CAI-1", "--name", "Cairo")
    cli(db, "branch", "create", "--actor", "alice", "--code", "ALX-1", "--name", "Alex")
    drain(capsys)
    assert cli(db, *dispatch_args("2", json=True)) == 0
    assert captured_json(capsys)["status"] == "in_transit"
    assert cli(db, "transfer", "list", "--status", "in_transit", "--json") == 0
    assert [t["code"] for t in captured_json(capsys)] == ["TR-1"]
    assert cli(db, "branch", "overdue-transfers", "--as-of", "2026-12-27", "--json") == 0
    overdue = captured_json(capsys)
    assert overdue[0]["entity_code"] == "STD-1" and overdue[0]["days_in_transit"] == 7
    assert (
        cli(
            db,
            "transfer",
            "receive",
            "1",
            "--actor",
            "bob",
            "--received-on",
            "2026-12-27",
            "--json",
        )
        == 0
    )
    assert captured_json(capsys)["status"] == "received"
    # Receiving again is a negative answer: exit 1.
    assert cli(db, "transfer", "receive", "1", "--actor", "bob", "--received-on", "2026-12-28") == 1
    drain(capsys)


def test_branch_cli_errors(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    seed_lab_cli(db)
    drain(capsys)
    assert cli(db, "branch", "show", "99") == 2
    drain(capsys)
    assert (
        cli(db, "branch", "create", "--actor", "alice", "--code", "bad code", "--name", "Bad") == 2
    )
    drain(capsys)
    assert cli(db, *dispatch_args("1")) == 2
    drain(capsys)
