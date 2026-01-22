"""CLI leaves for replicates and the outlier-review workflow."""

from pathlib import Path
from typing import Any

import pytest

from helpers import add_point_cli, cli_exit, cli_json, create_job_cli, drain, run_cli

WILD = ("10.0", "10.1", "9.9", "10.2", "9.8", "14.5")


def _m(db: Path, capsys: pytest.CaptureFixture[str], command: str) -> Any:
    """One measurement leaf by its argv text, JSON payload back."""
    return cli_json(db, capsys, "measurement", *command.split())


def _seed_wild_point(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert create_job_cli(db) == 0
    assert add_point_cli(db) == 0
    drain(capsys)
    for value in WILD:
        argv = f"replicate-add 1 --actor alice --phase as_found --value {value}"
        assert run_cli(db, "measurement", *argv.split(), "--on", "2026-12-05") == 0
    drain(capsys)


def test_replicate_leaves(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _seed_wild_point(lab_db, capsys)
    rows = _m(lab_db, capsys, "replicate-list 1 --phase as_found")
    assert [row["value"] for row in rows] == ["10", "10.1", "9.9", "10.2", "9.8", "14.5"]
    summary = _m(lab_db, capsys, "replicate-summary 1 --phase as_found")
    assert summary["sample_size"] == 6
    assert summary["minimum"] == "9.8"
    assert summary["maximum"] == "14.5"
    assert summary["value_range"] == "4.7"


def test_outlier_review_and_decision_leaves(
    lab_db: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _seed_wild_point(lab_db, capsys)
    review = "outlier-review 1 --actor alice --phase as_found --on 2026-12-06"
    rows = _m(lab_db, capsys, review)
    assert [row["method"] for row in rows] == ["grubbs", "dixon"]
    assert [row["status"] for row in rows] == ["flagged", "flagged"]
    assert len(_m(lab_db, capsys, "outlier-list --status flagged")) == 2
    held = _m(lab_db, capsys, "outlier-hold 1 --actor bob --on 2026-12-07 --note checking")
    assert held["status"] == "held"
    # Alice ran the review; she cannot release her own flag.
    release = "measurement outlier-release 1 --actor alice --on 2026-12-07 --note fine"
    assert cli_exit(lab_db, capsys, *release.split()) == 1
    released = _m(
        lab_db, capsys, "outlier-release 1 --actor bob --on 2026-12-07 --note honest-scatter"
    )
    assert released["status"] == "released"
    confirmed = _m(
        lab_db, capsys, "outlier-confirm 2 --actor alice --on 2026-12-07 --note dropped-digit"
    )
    assert confirmed["status"] == "confirmed"
    assert _m(lab_db, capsys, "outlier-list --status flagged") == []


def test_outlier_review_job_leaf(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _seed_wild_point(lab_db, capsys)
    command = "outlier-review-job --job 1 --actor alice --phase as_found --on 2026-12-06"
    summary = _m(lab_db, capsys, command)
    assert summary["points_reviewed"] == 1
    assert summary["flagged"] == 2
    assert summary["clear"] == 0
    assert summary["skipped_insufficient"] == 0
