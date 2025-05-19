"""Supplier evaluation through the CLI."""

from pathlib import Path

import pytest

from helpers import cli_json, create_lab_cli


def test_supplier_evaluation_cli(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    lab = create_lab_cli(lab_db, capsys)
    assert lab["code"] == "EXT-CLI"
    evaluation = cli_json(
        lab_db,
        capsys,
        "subcontract",
        "evaluate",
        "--actor",
        "alice",
        "--code",
        "EV-CLI",
        "--lab",
        "1",
        "--period-start",
        "2026-01-01",
        "--period-end",
        "2026-12-15",
        "--quality",
        "5",
        "--turnaround",
        "4",
        "--communication",
        "4",
        "--price",
        "3",
        "--on",
        "2026-12-15",
    )
    assert evaluation["outcome"] == "approved"
    assert evaluation["overall_score"] == "4.3"
    standing = cli_json(lab_db, capsys, "subcontract", "standing", "--as-of", "2026-12-20")
    assert standing[0]["status"] == "approved"
    evaluations = cli_json(lab_db, capsys, "subcontract", "evaluations", "--lab", "1")
    assert [row["code"] for row in evaluations] == ["EV-CLI"]
    due = cli_json(
        lab_db,
        capsys,
        "subcontract",
        "evaluations-due",
        "--as-of",
        "2027-11-20",
        "--within-days",
        "60",
    )
    assert due[0]["subcontractor_code"] == "EXT-CLI"
