"""Certification, training and authorization CLI flows."""

from pathlib import Path

import pytest

from helpers import captured_json, drain, run_cli, seed_lab_cli


def test_certification_and_training_cli(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    seed_lab_cli(db)
    drain(capsys)
    record = [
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
        "--json",
    ]
    assert run_cli(db, *record) == 0
    assert captured_json(capsys)["code"] == "CERT-9"
    assert run_cli(db, "certification", "list", "--technician", "1", "--json") == 0
    assert [row["title"] for row in captured_json(capsys)] == ["Electrical safety"]
    assert run_cli(db, "certification", "expiring", "--as-of", "2026-05-15", "--json") == 0
    expiring = captured_json(capsys)
    assert expiring[0]["days_left"] == 17
    assert run_cli(db, "certification", "coverage", "--as-of", "2026-05-15", "--json") == 0
    assert captured_json(capsys)["certifications_current"] == 1
    training = [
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
        "--json",
    ]
    assert run_cli(db, *training) == 0
    assert captured_json(capsys)["outcome"] == "pass"
    assert run_cli(db, "training", "summary", "--json") == 0
    summary = captured_json(capsys)
    assert any(row["total_hours"] == 16.0 for row in summary)
    revoke = [
        "certification",
        "revoke",
        "1",
        "--actor",
        "alice",
        "--on",
        "2026-05-20",
        "--reason",
        "Issuer withdrew it",
        "--json",
    ]
    assert run_cli(db, *revoke) == 0
    assert captured_json(capsys)["status"] == "revoked"


def test_authorization_cli(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    seed_lab_cli(db)
    drain(capsys)
    create = [
        "procedure",
        "create",
        "--actor",
        "alice",
        "--code",
        "SOP-1",
        "--name",
        "Caliper SOP",
        "--type",
        "caliper",
        "--required-level",
        "2",
    ]
    assert run_cli(db, *create) == 0
    drain(capsys)
    grant = [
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
        "--json",
    ]
    assert run_cli(db, *grant) == 0
    assert captured_json(capsys)["status"] == "active"
    assert run_cli(db, "authorization", "matrix", "--as-of", "2026-06-01", "--json") == 0
    matrix = captured_json(capsys)
    assert matrix[0]["current"] is True
    suspend = [
        "authorization",
        "status",
        "1",
        "--actor",
        "alice",
        "--status",
        "suspended",
        "--reason",
        "Investigation",
        "--json",
    ]
    assert run_cli(db, *suspend) == 0
    assert captured_json(capsys)["status"] == "suspended"
    assert run_cli(db, "authorization", "gaps", "--as-of", "2026-06-01", "--json") == 0
    assert captured_json(capsys)["procedures"] != []
