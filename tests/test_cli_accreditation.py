"""Scope commands through the CLI."""

from pathlib import Path

import pytest

from helpers import cli_json, command_json


def test_scope_flow(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    scope = cli_json(
        lab_db,
        capsys,
        "scope",
        "create",
        "--actor",
        "alice",
        "--code",
        "SCOPE-LEN",
        "--parameter",
        "length",
        "--range-low",
        "0",
        "--range-high",
        "300",
        "--unit",
        "mm",
        "--cmc",
        "0.01",
        "--valid-from",
        "2026-01-01",
    )
    assert scope["status"] == "active"
    check = cli_json(
        lab_db,
        capsys,
        "scope",
        "check",
        "--parameter",
        "length",
        "--value",
        "150",
        "--unit",
        "mm",
        "--uncertainty",
        "0.02",
        "--as-of",
        "2026-12-25",
    )
    assert check["accredited"] is True
    rows = cli_json(lab_db, capsys, "scope", "list", "--parameter", "length")
    assert [row["code"] for row in rows] == ["SCOPE-LEN"]


def test_scope_readiness_leaves(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    create = (
        "scope create --actor alice --code SCOPE-READY --parameter length"
        " --range-low 0 --range-high 300 --unit mm --cmc 0.01"
        " --valid-from 2026-01-01 --valid-to 2027-03-31"
    )
    scope = command_json(lab_db, capsys, create)
    expiry = cli_json(lab_db, capsys, "scope", "expiry", "--as-of", "2026-12-26")
    assert expiry[0]["bucket"] == "within-180-days"
    gaps_command = (
        "scope gaps --parameter length --unit mm --range-low 0 --range-high 500 --as-of 2026-12-26"
    )
    gaps = command_json(lab_db, capsys, gaps_command)
    assert gaps[0]["gap_low"] == "300"
    card = cli_json(lab_db, capsys, "scope", "scorecard", "--as-of", "2026-12-26")
    assert card[0]["verdict"] == "at-risk"
    totals = cli_json(lab_db, capsys, "scope", "readiness-totals", "--as-of", "2026-12-26")
    assert totals["at_risk"] == 1
    profile = cli_json(lab_db, capsys, "scope", "cmc-profile", str(scope["id"]))
    assert len(profile) == 3
    coverage = cli_json(lab_db, capsys, "scope", "coverage", "--as-of", "2026-12-26")
    assert coverage[0]["active_scopes"] == 1
    branches = cli_json(lab_db, capsys, "scope", "branch-coverage", "--as-of", "2026-12-26")
    assert branches[0]["branch_code"] == "UNSCOPED"
    bodies = cli_json(lab_db, capsys, "scope", "body-coverage", "--as-of", "2026-12-26")
    assert bodies[0]["accrediting_body"] == "(none recorded)"
    cadence = cli_json(lab_db, capsys, "scope", "assessment-cadence", "--as-of", "2026-12-26")
    assert cadence[0]["state"] == "never assessed"
    renewal = cli_json(lab_db, capsys, "scope", "renewal-plan", "--as-of", "2026-12-26")
    assert isinstance(renewal, list)
    assert cli_json(lab_db, capsys, "scope", "assessment-outcomes") == []
    certs = cli_json(lab_db, capsys, "scope", "certificates", "--as-of", "2026-12-26")
    assert certs[0]["verdict"] == "unreferenced claims"
