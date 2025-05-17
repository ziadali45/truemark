"""Subcontract CLI flow."""

from pathlib import Path

import pytest

from helpers import cli_json, create_job_cli, create_lab_cli, drain, seeded_cli


def test_subcontract_flow_via_cli(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    seeded_cli(db, capsys)
    assert create_job_cli(db) == 0
    drain(capsys)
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
