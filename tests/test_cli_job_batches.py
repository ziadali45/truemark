"""Job batch CLI through the real entry point."""

from pathlib import Path

import pytest

from helpers import cli_exit, cli_json, create_job_cli, quiet


def _batch_create_args(code: str, operation: str, jobs: str) -> tuple[str, ...]:
    head = ("job", "batch-create", "--actor", "alice", "--code", code)
    return (*head, "--operation", operation, "--jobs", jobs, "--on", "2026-12-16")


def test_job_batch_cli_flow(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = lab_db
    quiet(capsys, create_job_cli(db))
    argv = (*_batch_create_args("BATCH-1", "transition", "1"), "--target-status", "scheduled")
    created = cli_json(db, capsys, *argv)
    assert created["status"] == "draft" and created["operation"] == "transition"
    assert [row["code"] for row in cli_json(db, capsys, "job", "batch-list")] == ["BATCH-1"]
    assert cli_json(db, capsys, "job", "batch-show", "1")["code"] == "BATCH-1"
    ran = cli_json(db, capsys, "job", "batch-run", "1", "--actor", "alice", "--on", "2026-12-17")
    assert ran["status"] == "completed" and ran["succeeded"] == 1
    items = cli_json(db, capsys, "job", "batch-items", "1")
    assert items[0]["outcome"] == "succeeded" and items[0]["job_id"] == 1
    summary = cli_json(db, capsys, "job", "batch-summary", "1")
    assert (summary["total"], summary["succeeded"], summary["failed"]) == (1, 1, 0)
    assert (
        cli_exit(db, capsys, "job", "batch-run", "1", "--actor", "alice", "--on", "2026-12-18") == 1
    )
    bad = cli_exit(db, capsys, *_batch_create_args("BATCH-2", "assign", "x"))
    assert bad == 2
