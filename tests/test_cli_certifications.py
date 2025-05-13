"""Certification, training and authorization CLI flows."""

from pathlib import Path

import pytest

from helpers import cli_json, create_procedure_cli, drain, seeded_cli


def test_certification_and_training_cli(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    seeded_cli(db, capsys)
    recorded = cli_json(
        db,
        capsys,
        "certification",
        "record",
        "--actor",
        "alice",
        "--code",
        "CERT-9",
        "--technician",
        "1",
        "--title",
        "Electrical safety",
        "--issuer",
        "Board",
        "--issued-on",
        "2025-06-01",
        "--expires-on",
        "2026-06-01",
    )
    assert recorded["code"] == "CERT-9"
    listed = cli_json(db, capsys, "certification", "list", "--technician", "1")
    assert [row["title"] for row in listed] == ["Electrical safety"]
    expiring = cli_json(db, capsys, "certification", "expiring", "--as-of", "2026-05-15")
    assert expiring[0]["days_left"] == 17
    coverage = cli_json(db, capsys, "certification", "coverage", "--as-of", "2026-05-15")
    assert coverage["certifications_current"] == 1
    training = cli_json(
        db,
        capsys,
        "training",
        "record",
        "--actor",
        "alice",
        "--technician",
        "1",
        "--course",
        "Uncertainty basics",
        "--completed-on",
        "2026-02-01",
        "--hours",
        "16",
        "--outcome",
        "pass",
    )
    assert training["outcome"] == "pass"
    summary = cli_json(db, capsys, "training", "summary")
    assert any(row["total_hours"] == 16.0 for row in summary)
    revoked = cli_json(
        db,
        capsys,
        "certification",
        "revoke",
        "1",
        "--actor",
        "alice",
        "--on",
        "2026-05-20",
        "--reason",
        "Issuer withdrew it",
    )
    assert revoked["status"] == "revoked"


def test_authorization_cli(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    seeded_cli(db, capsys)
    assert create_procedure_cli(db) == 0
    drain(capsys)
    granted = cli_json(
        db,
        capsys,
        "authorization",
        "grant",
        "--actor",
        "alice",
        "--technician",
        "1",
        "--procedure",
        "1",
        "--authorized-on",
        "2026-01-01",
        "--expires-on",
        "2027-01-01",
    )
    assert granted["status"] == "active"
    matrix = cli_json(db, capsys, "authorization", "matrix", "--as-of", "2026-06-01")
    assert matrix[0]["current"] is True
    suspended = cli_json(
        db,
        capsys,
        "authorization",
        "status",
        "1",
        "--actor",
        "alice",
        "--status",
        "suspended",
        "--reason",
        "Investigation",
    )
    assert suspended["status"] == "suspended"
    gaps = cli_json(db, capsys, "authorization", "gaps", "--as-of", "2026-06-01")
    assert gaps["procedures"] != []
