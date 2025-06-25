"""Job batch CLI through the real entry point."""

from pathlib import Path

import pytest

from helpers import cli_exit, cli_json, create_job_cli, drain


def test_job_batch_cli_flow(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = lab_db
    create_job_cli(db)
    drain(capsys)
    created = cli_json(
        db,
        capsys,
        "job",
        "batch-create",
        "--actor",
        "alice",
        "--code",
        "BATCH-1",
        "--operation",
        "transition",
        "--jobs",
        "1",
        "--target-status",
        "scheduled",
        "--on",
        "2026-12-16",
    )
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
    bad = cli_exit(
        db,
        capsys,
        "job",
        "batch-create",
        "--actor",
        "alice",
        "--code",
        "BATCH-2",
        "--operation",
        "assign",
        "--jobs",
        "x",
        "--on",
        "2026-12-16",
    )
    assert bad == 2
