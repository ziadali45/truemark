import json
from pathlib import Path

import pytest

from helpers import create_invoice_cli, issue_certificate_cli
from helpers import run_cli as run
from test_cli_certificates import complete_job


def test_due_summary_and_audit(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = lab_db
    complete_job(db)
    issue_certificate_cli(db)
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
    assert summary["average_turnaround_days"] == 9.0
    assert summary["pass_rate_percent"] == 100.0
    assert run(db, "audit", "--entity-type", "certificate", "--json") == 0
    entries = json.loads(capsys.readouterr().out)
    assert entries[0]["action"] == "certificate.issue"
    assert entries[0]["actor"] == "alice"


def test_revenue_report_cli(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = lab_db
    complete_job(db)
    assert create_invoice_cli(db) == 0
    capsys.readouterr()
    issued = run(
        db, "invoice", "transition", "1", "--actor", "alice", "--to", "issued", "--on", "2026-12-12"
    )
    assert issued == 0
    capsys.readouterr()
    code = run(
        db,
        "report",
        "revenue-customer",
        "--from",
        "2026-12-01",
        "--to",
        "2026-12-31",
        "--json",
    )
    assert code == 0
    rows = json.loads(capsys.readouterr().out)
    assert rows[0]["customer_code"] == "ACME"
    assert rows[0]["revenue_cents"] == 15000
    code = run(
        db, "report", "revenue-period", "--from", "2026-12-01", "--to", "2026-12-31", "--json"
    )
    assert code == 0
    assert json.loads(capsys.readouterr().out)[0]["period"] == "2026-12"
    bad = run(
        db, "report", "revenue-period", "--from", "2027-01-01", "--to", "2026-12-01", "--json"
    )
    assert bad == 2
