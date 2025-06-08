"""Retention policy, legal hold and archive batch CLI."""

from pathlib import Path

import pytest

from helpers import cli_json, drain, run_cli, seeded_cli


def test_retention_cli_flow(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    seeded_cli(db, capsys)
    policy = cli_json(
        db,
        capsys,
        "retention",
        "policy",
        "--actor",
        "alice",
        "--record-type",
        "invoices",
        "--years",
        "10",
        "--basis",
        "tax law",
        "--on",
        "2026-12-01",
    )
    assert policy["retention_years"] == 10
    policies = cli_json(db, capsys, "retention", "policies")
    assert [row["record_type"] for row in policies] == ["invoices"]
    hold = cli_json(
        db,
        capsys,
        "retention",
        "hold",
        "--actor",
        "alice",
        "--code",
        "LH-1",
        "--record-type",
        "invoices",
        "--customer",
        "1",
        "--reason",
        "dispute",
        "--on",
        "2026-12-20",
    )
    assert hold["status"] == "active"
    holds = cli_json(db, capsys, "retention", "holds", "--status", "active")
    assert [row["code"] for row in holds] == ["LH-1"]
    batch = cli_json(
        db,
        capsys,
        "retention",
        "archive-assess",
        "--actor",
        "alice",
        "--code",
        "ARC-1",
        "--record-type",
        "invoices",
        "--as-of",
        "2040-01-01",
    )
    assert batch["status"] == "assessed"
    assert batch["retention_years"] == 10
    batches = cli_json(db, capsys, "retention", "archive-batches")
    assert [row["code"] for row in batches] == ["ARC-1"]
    approved = cli_json(db, capsys, "retention", "archive-approve", "1", "--actor", "bob")
    assert approved["status"] == "approved"
    done = cli_json(
        db,
        capsys,
        "retention",
        "archive-complete",
        "1",
        "--actor",
        "bob",
        "--archived",
        "0",
        "--on",
        "2040-01-02",
    )
    assert done["status"] == "completed"
    summary = cli_json(db, capsys, "retention", "archive-summary")
    assert summary["total_batches"] == 1
    assert summary["active_holds"] == 1
    released = cli_json(
        db,
        capsys,
        "retention",
        "release-hold",
        "1",
        "--actor",
        "bob",
        "--reason",
        "settled",
        "--on",
        "2026-12-25",
    )
    assert released["status"] == "released"
    assert run_cli(db, "retention", "report", "--as-of", "2040-01-01") == 0
    assert "invoices" in capsys.readouterr().out
    drain(capsys)
