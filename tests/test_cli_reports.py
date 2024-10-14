import json
from pathlib import Path

import pytest

from helpers import run_cli as run
from test_cli_certificates import complete_job


def test_due_summary_and_audit(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = tmp_path / "lab.db"
    complete_job(db)
    run(
        db,
        "certificate",
        "issue",
        "--actor",
        "alice",
        "--job",
        "1",
        "--number",
        "CERT-1",
        "--issued-on",
        "2026-12-11",
    )
    capsys.readouterr()
    assert run(db, "due", "--as-of", "2027-12-01", "--within-days", "30", "--json") == 0
    due = json.loads(capsys.readouterr().out)
    assert due[0]["code"] == "CAL-1"
    assert due[0]["days_until_due"] == 9
    assert due[0]["overdue"] is False
    assert run(db, "summary", "--as-of", "2026-12-20", "--json") == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["completed_jobs"] == 1
    assert summary["certificates_issued"] == 1
    assert run(db, "audit", "--entity-type", "certificate", "--json") == 0
    entries = json.loads(capsys.readouterr().out)
    assert entries[0]["action"] == "certificate.issue"
    assert entries[0]["actor"] == "alice"
