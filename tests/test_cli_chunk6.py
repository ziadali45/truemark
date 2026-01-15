"""CLI leaves added with the round 8 final chunk reports."""

from pathlib import Path

import pytest

from helpers import cli_exit, cli_json, create_job_cli, create_procedure_cli, quiet


def test_competency_cliffs_and_renewals_leaves(
    lab_db: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = lab_db
    recorded = cli_exit(
        db,
        capsys,
        "competency",
        "record",
        "--actor",
        "alice",
        "--technician",
        "1",
        "--instrument-type",
        "caliper",
        "--level",
        "3",
        "--assessed-on",
        "2026-01-01",
        "--expires-on",
        "2027-02-28",
    )
    assert recorded == 0
    cliffs = cli_json(db, capsys, "competency", "cliffs", "--as-of", "2026-12-10")
    assert cliffs[0]["instrument_type"] == "caliper"
    assert cliffs[0]["competent_now"] == 1
    assert cliffs[0]["drops_below_one_on"] == "2027-03-01"
    renewals = cli_json(db, capsys, "competency", "renewals", "--as-of", "2026-12-10")
    assert renewals[0]["sole_holder"] is True
    assert renewals[0]["days_left"] == 80


def test_schedule_optimisation_leaves(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = lab_db
    assert quiet(capsys, create_job_cli(db)) == 0
    queues = cli_json(db, capsys, "schedule", "optimise", "--as-of", "2026-12-10")
    assert queues[0]["open_jobs"] == 1
    assert queues[0]["estimated_minutes"] == 60
    moves = cli_json(db, capsys, "schedule", "moves", "--as-of", "2026-12-10")
    assert moves == []
    unassigned = cli_json(db, capsys, "schedule", "unassigned", "--as-of", "2026-12-10")
    assert unassigned == []


def test_public_lookup_leaf_and_unknown_refusal(
    lab_db: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = lab_db
    missing = cli_exit(
        db, capsys, "certificate", "public-lookup", "--number", "CERT-X", "--as-of", "2026-12-10"
    )
    assert missing != 0


def test_budget_sensitivity_leaf(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = lab_db
    assert quiet(capsys, create_procedure_cli(db)) == 0
    head = ("procedure", "add-component", "--actor", "alice", "--procedure", "1")
    for name, estimate in (("standard", "0.004"), ("repeatability", "0.003")):
        flags = ("--name", name, "--kind", "type_b", "--distribution", "normal")
        assert cli_exit(db, capsys, *head, *flags, "--estimate", estimate) == 0
    rows = cli_json(db, capsys, "report", "budget-sensitivity", "--procedure", "1")
    assert [row["name"] for row in rows] == ["standard", "repeatability"]
    assert rows[0]["rank"] == 1
    assert float(rows[0]["variance_share_pct"]) > 60
