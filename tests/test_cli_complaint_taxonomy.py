"""Complaint taxonomy CLI leaves."""

from pathlib import Path

import pytest

from helpers import ACTOR, cli_exit, cli_json


def test_taxonomy_cli(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = lab_db
    received = cli_json(
        db,
        capsys,
        "complaint",
        "receive",
        "--actor",
        ACTOR,
        "--on",
        "2026-12-01",
        "--customer",
        "1",
        "--code",
        "CMP-CLI",
        "--channel",
        "email",
        "--category",
        "result",
        "--description",
        "Reading looks wrong",
    )
    complaint_id = str(received["id"])
    classify = (
        "complaint",
        "classify",
        complaint_id,
        "--actor",
        ACTOR,
        "--on",
        "2026-12-03",
        "--category",
        "equipment",
        "--subcategory",
        "damage",
    )
    assert cli_exit(db, capsys, *classify) == 1
    for verb in ("acknowledge", "investigate"):
        cli_json(
            db, capsys, "complaint", verb, complaint_id, "--actor", ACTOR, "--on", "2026-12-02"
        )
    unclassified = cli_json(db, capsys, "complaint", "unclassified")
    assert [row["complaint_code"] for row in unclassified] == ["CMP-CLI"]
    assert cli_json(db, capsys, *classify)["subcategory"] == "damage"
    shown = cli_json(db, capsys, "complaint", "classification", complaint_id)
    assert shown["root_cause_category"] == "equipment"
    assert len(cli_json(db, capsys, "complaint", "taxonomy")) == 29
    period = ("--from", "2026-12-01", "--to", "2026-12-31")
    trend = cli_json(db, capsys, "complaint", "trend", *period)
    assert trend[0]["period"] == "2026-12"
    summary = cli_json(db, capsys, "complaint", "taxonomy-summary", *period)
    assert summary["top_category"] == "equipment"
