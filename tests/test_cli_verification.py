"""Certificate verification CLI."""

from pathlib import Path

import pytest

from helpers import cli_json, drain, issue_certificate_cli
from test_cli_certificates import complete_job


def test_verification_cli_flow(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = lab_db
    complete_job(db)
    drain(capsys)
    assert issue_certificate_cli(db) == 0
    drain(capsys)
    code = cli_json(
        db,
        capsys,
        "certificate",
        "verification-code",
        "1",
        "--actor",
        "alice",
        "--on",
        "2026-12-11",
    )
    assert code["code"].startswith("TM-")
    codes = cli_json(db, capsys, "certificate", "verification-codes", "--status", "active")
    assert [row["code"] for row in codes] == [code["code"]]
    qr = cli_json(db, capsys, "certificate", "verification-qr", "1")
    assert qr["certificate"] == "CERT-1"
    assert qr["uri"].startswith("truemark://verify/")
    verified = cli_json(
        db,
        capsys,
        "certificate",
        "verify",
        "--code",
        code["code"],
        "--as-of",
        "2026-12-20",
        "--channel",
        "qr",
    )
    assert verified["outcome"] == "valid"
    assert verified["certificate_number"] == "CERT-1"
    summary = cli_json(db, capsys, "certificate", "verification-summary")
    assert summary["active_codes"] == 1
    assert summary["total_checks"] == 1
    revoked = cli_json(
        db,
        capsys,
        "certificate",
        "verification-revoke",
        "1",
        "--actor",
        "bob",
        "--reason",
        "reprint",
        "--on",
        "2026-12-21",
    )
    assert revoked["status"] == "revoked"
    again = cli_json(
        db, capsys, "certificate", "verify", "--code", code["code"], "--as-of", "2026-12-22"
    )
    assert again["outcome"] == "revoked"
