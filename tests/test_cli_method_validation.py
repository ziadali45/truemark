"""Method validation CLI leaves."""

from pathlib import Path

import pytest

from helpers import ACTOR, cli_exit, cli_json


def test_method_validation_cli(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = lab_db
    created = cli_json(
        db,
        capsys,
        "method-validation",
        "create",
        "--actor",
        ACTOR,
        "--on",
        "2026-12-01",
        "--code",
        "VAL-CLI",
        "--title",
        "Torque method",
        "--method-ref",
        "SOP-TQ-04",
        "--owner",
        "sam",
        "--due-on",
        "2026-12-20",
    )
    validation_id = str(created["id"])
    criterion = cli_json(
        db,
        capsys,
        "method-validation",
        "add-criterion",
        validation_id,
        "--actor",
        ACTOR,
        "--parameter",
        "bias",
        "--kind",
        "max_bias",
        "--limit",
        "0.5",
        "--unit",
        "%",
    )
    verdict = cli_json(db, capsys, "method-validation", "verdict", validation_id)
    assert verdict["verdict"] == "incomplete"
    approve = (
        "method-validation",
        "approve",
        validation_id,
        "--actor",
        ACTOR,
        "--on",
        "2026-12-07",
        "--conclusion",
        "Evidence reviewed",
    )
    assert cli_exit(db, capsys, *approve) == 1
    cli_json(
        db,
        capsys,
        "method-validation",
        "record-result",
        str(criterion["id"]),
        "--actor",
        ACTOR,
        "--on",
        "2026-12-05",
        "--value",
        "-0.4",
    )
    assert cli_json(db, capsys, "method-validation", "verdict", validation_id)["verdict"] == "pass"
    verdicts = cli_json(db, capsys, "method-validation", "verdicts", validation_id)
    assert verdicts[0]["verdict"] == "pass"
    criteria = cli_json(db, capsys, "method-validation", "criteria", validation_id)
    assert criteria[0]["parameter"] == "bias"
    results = cli_json(db, capsys, "method-validation", "results", validation_id)
    assert len(results) == 1
    assert cli_json(db, capsys, *approve)["status"] == "approved"
    shown = cli_json(db, capsys, "method-validation", "show", validation_id)
    assert shown["code"] == "VAL-CLI"
    listing = cli_json(db, capsys, "method-validation", "list", "--status", "approved")
    assert [row["code"] for row in listing] == ["VAL-CLI"]
    summary = cli_json(db, capsys, "method-validation", "summary", "--as-of", "2026-12-25")
    assert summary["by_status"]["approved"] == 1
    assert cli_exit(db, capsys, "method-validation", "verdict", "999") != 0
