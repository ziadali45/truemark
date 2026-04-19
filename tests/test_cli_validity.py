"""Validity export leaves through the real entry point."""

from pathlib import Path

import pytest

from helpers import cli_exit, cli_json, command_json, issue_certificate_cli, quiet
from test_cli_certificates import complete_job


def _issued(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    quiet(capsys, complete_job(lab_db))
    assert quiet(capsys, issue_certificate_cli(lab_db)) == 0


def test_validity_export_leaves(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _issued(lab_db, capsys)
    rows = cli_json(lab_db, capsys, "certificate", "validity-export", "--as-of", "2027-01-15")
    assert [row["number"] for row in rows] == ["CERT-1"]
    assert rows[0]["verdict"] == "in_force" and rows[0]["current_number"] == "CERT-1"
    past = cli_json(
        lab_db,
        capsys,
        "certificate",
        "validity-export",
        "--as-of",
        "2028-06-01",
        "--verdict",
        "past_due",
    )
    assert [row["number"] for row in past] == ["CERT-1"]
    summary = cli_json(lab_db, capsys, "certificate", "validity-summary", "--as-of", "2027-01-15")
    assert summary["total"] == 1 and summary["in_force"] == 1
    buckets = cli_json(lab_db, capsys, "certificate", "validity-buckets", "--as-of", "2027-01-15")
    assert buckets[-1]["bucket"] == "due_over_180" and buckets[-1]["certificates"] == 1


def test_validity_expiring_and_csv_leaves(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _issued(lab_db, capsys)
    soon = cli_json(
        lab_db,
        capsys,
        "certificate",
        "validity-expiring",
        "--as-of",
        "2027-01-15",
        "--within-days",
        "400",
    )
    assert [row["number"] for row in soon] == ["CERT-1"]
    not_soon = command_json(
        lab_db, capsys, "certificate validity-expiring --as-of 2027-01-15 --within-days 30"
    )
    assert not_soon == []
    payload = cli_json(lab_db, capsys, "certificate", "validity-csv", "--as-of", "2027-01-15")
    assert payload["row_count"] == 1 and payload["verdict"] == "all"
    assert "CERT-1,in_force," in payload["csv_text"]
    bad = cli_exit(lab_db, capsys, "certificate", "validity-export", "--verdict", "pending")
    assert bad == 2
