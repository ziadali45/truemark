"""Data review CLI through the real entry point."""

from pathlib import Path
from typing import Any

import pytest

from helpers import add_point_cli, cli_exit, cli_json, create_job_cli, record_cli


def _awaiting(lab_db: Path, capsys: pytest.CaptureFixture[str], *, measured: bool) -> None:
    create_job_cli(lab_db)
    if measured:
        add_point_cli(lab_db)
        record_cli(lab_db, "as_found", "10.9")
        record_cli(lab_db, "as_left", "10.1")
    capsys.readouterr()
    for target in ("scheduled", "in_progress", "awaiting_review"):
        cli_json(lab_db, capsys, "job", "transition", "1", "--actor", "alice", "--to", target)


def _complete(lab_db: Path, capsys: pytest.CaptureFixture[str], on: str) -> Any:
    return cli_json(
        lab_db,
        capsys,
        "job",
        "transition",
        "1",
        "--actor",
        "alice",
        "--to",
        "completed",
        "--on",
        on,
    )


def test_data_review_cli_flow(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _awaiting(lab_db, capsys, measured=True)

    def dr(*argv: str) -> Any:
        return cli_json(lab_db, capsys, "data-review", *argv)

    def refused(*argv: str) -> int:
        return cli_exit(lab_db, capsys, "data-review", *argv)

    # Self-review is refused; bob is the second person.
    assert (
        refused("submit", "1", "--actor", "alice", "--reviewer", "alice", "--on", "2026-12-10") == 1
    )
    submitted = dr("submit", "1", "--actor", "alice", "--reviewer", "bob", "--on", "2026-12-10")
    assert submitted["status"] == "pending" and submitted["reviewer"] == "bob"
    assert dr("checklist", "1")["ready"] is True and dr("show", "1")["job_id"] == 1
    queue = dr("queue", "--as-of", "2026-12-13")
    assert [(r["job_code"], r["age_days"], r["waiting_band"]) for r in queue] == [
        ("JOB-1", 3, "ageing")
    ]
    finding = dr(
        "add-finding",
        "1",
        "--actor",
        "bob",
        "--category",
        "documentation",
        "--severity",
        "major",
        "--detail",
        "sign the worksheet",
        "--on",
        "2026-12-11",
    )
    assert refused("approve", "1", "--actor", "bob", "--on", "2026-12-11") == 1
    dr(
        "resolve-finding",
        str(finding["id"]),
        "--actor",
        "alice",
        "--resolution",
        "signed",
        "--on",
        "2026-12-12",
    )
    assert len(dr("findings", "1")) == 1
    assert dr("approve", "1", "--actor", "bob", "--on", "2026-12-12")["status"] == "approved"
    assert [r["id"] for r in dr("list", "--status", "approved")] == [1]
    assert dr("workload")[0]["approved"] == 1
    stats = dr("stats", "--as-of", "2026-12-12")
    assert stats["approval_rate_pct"] == 100.0 and stats["avg_turnaround_days"] == 2.0
    assert _complete(lab_db, capsys, "2026-12-12")["status"] == "completed"


def test_pending_review_blocks_and_changes_send_job_back(
    lab_db: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _awaiting(lab_db, capsys, measured=False)

    def dr(*argv: str) -> Any:
        return cli_json(lab_db, capsys, "data-review", *argv)

    dr("submit", "1", "--actor", "alice", "--reviewer", "bob", "--on", "2026-12-10")
    blocked = cli_exit(
        lab_db,
        capsys,
        "job",
        "transition",
        "1",
        "--actor",
        "alice",
        "--to",
        "completed",
        "--on",
        "2026-12-11",
    )
    assert blocked == 1
    rejected = dr(
        "request-changes",
        "1",
        "--actor",
        "bob",
        "--on",
        "2026-12-11",
        "--reason",
        "no readings yet",
    )
    assert rejected["status"] == "changes_requested"
    assert cli_json(lab_db, capsys, "job", "show", "1")["status"] == "in_progress"
    assert (
        cli_exit(
            lab_db,
            capsys,
            "data-review",
            "reject",
            "1",
            "--actor",
            "bob",
            "--on",
            "2026-12-12",
            "--reason",
            "again",
        )
        == 1
    )
