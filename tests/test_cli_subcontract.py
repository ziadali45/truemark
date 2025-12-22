"""Subcontract CLI flow."""

from pathlib import Path

import pytest

from helpers import (
    cli_exit,
    cli_json,
    command_json,
    create_job_cli,
    create_lab_cli,
    quiet,
    seeded_cli,
)


def test_subcontract_flow_via_cli(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    seeded_cli(db, capsys)
    assert quiet(capsys, create_job_cli(db)) == 0
    lab = create_lab_cli(db, capsys)
    assert lab["code"] == "EXT-CLI"
    assert len(cli_json(db, capsys, "subcontract", "labs")) == 1
    sent = cli_json(
        db,
        capsys,
        "subcontract",
        "send",
        "--actor",
        "alice",
        "--code",
        "SUB-CLI",
        "--job",
        "1",
        "--lab",
        "1",
        "--on",
        "2026-12-05",
        "--promised-on",
        "2026-12-12",
    )
    assert sent["status"] == "sent"
    overdue = cli_json(db, capsys, "subcontract", "overdue", "--as-of", "2026-12-20")
    assert [row["code"] for row in overdue] == ["SUB-CLI"]
    returned = cli_json(
        db,
        capsys,
        "subcontract",
        "return",
        "1",
        "--actor",
        "alice",
        "--on",
        "2026-12-18",
        "--result",
        "pass",
        "--certificate-ref",
        "EXT-1",
    )
    assert returned["status"] == "returned"
    assert len(cli_json(db, capsys, "subcontract", "list", "--status", "returned")) == 1


def test_subcontractor_audit_flow_via_cli(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    seeded_cli(db, capsys)
    create_lab_cli(db, capsys)
    plan = command_json(
        db,
        capsys,
        "subcontract audit-plan --actor alice --code AUD-CLI --lab 1 --on 2027-01-10",
    )
    assert plan["risk_band"] == "medium"
    assert plan["due_on"] == "2028-01-10"
    again = "subcontract audit-plan --actor alice --code AUD-2 --lab 1 --on 2027-02-01"
    assert cli_exit(db, capsys, *again.split()) != 0
    scheduled = command_json(
        db,
        capsys,
        "subcontract audit-schedule 1 --actor alice --on 2027-03-01 --auditor priya",
    )
    assert scheduled["status"] == "scheduled"
    moved = command_json(
        db,
        capsys,
        "subcontract audit-reschedule 1 --actor alice --on 2027-04-01 --reason 'auditor ill'",
    )
    assert moved["reschedule_count"] == 1
    overdue = command_json(db, capsys, "subcontract audit-overdue --as-of 2028-02-01")
    assert overdue[0]["code"] == "AUD-CLI"
    done = command_json(
        db,
        capsys,
        "subcontract audit-complete 1 --actor alice --on 2027-04-01 "
        "--outcome pass --findings 'records sampled'",
    )
    assert done["outcome"] == "pass"
    rows = command_json(db, capsys, "subcontract audits --lab 1 --status completed")
    assert [row["code"] for row in rows] == ["AUD-CLI"]
