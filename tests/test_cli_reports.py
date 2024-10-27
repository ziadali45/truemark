from pathlib import Path

import pytest

from helpers import captured_json, create_invoice_cli, issue_certificate_cli
from helpers import run_cli as run
from test_cli_certificates import complete_job


def test_due_summary_and_audit(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = lab_db
    complete_job(db)
    issue_certificate_cli(db)
    capsys.readouterr()
    assert run(db, "due", "--as-of", "2027-12-01", "--within-days", "30", "--json") == 0
    due = captured_json(capsys)
    assert due[0]["code"] == "CAL-1"
    assert due[0]["days_until_due"] == 9
    assert due[0]["overdue"] is False
    assert run(db, "summary", "--as-of", "2026-12-20", "--json") == 0
    summary = captured_json(capsys)
    assert summary["completed_jobs"] == 1
    assert summary["certificates_issued"] == 1
    assert summary["average_turnaround_days"] == 9.0
    assert summary["pass_rate_percent"] == 100.0
    assert run(db, "audit", "--entity-type", "certificate", "--json") == 0
    entries = captured_json(capsys)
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
    rows = captured_json(capsys)
    assert rows[0]["customer_code"] == "ACME"
    assert rows[0]["revenue_cents"] == 15000
    code = run(
        db, "report", "revenue-period", "--from", "2026-12-01", "--to", "2026-12-31", "--json"
    )
    assert code == 0
    assert captured_json(capsys)[0]["period"] == "2026-12"
    bad = run(
        db, "report", "revenue-period", "--from", "2027-01-01", "--to", "2026-12-01", "--json"
    )
    assert bad == 2


def test_standard_usage_cli(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = lab_db
    complete_job(db)
    capsys.readouterr()
    assert run(db, "report", "standard-usage", "--json") == 0
    rows = captured_json(capsys)
    assert rows[0]["code"] == "STD-1"
    assert rows[0]["completed_jobs"] == 1
    assert run(db, "report", "standard-usage") == 0
    assert "STD-1" in capsys.readouterr().out


def test_operations_report_cli(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = lab_db
    complete_job(db)
    capsys.readouterr()
    assert run(db, "report", "technicians", "--json") == 0
    assert captured_json(capsys)[0]["completed_jobs"] == 1
    assert run(db, "report", "customers", "--as-of", "2026-12-20", "--json") == 0
    assert captured_json(capsys)[0]["code"] == "ACME"
    assert run(db, "report", "invoice-aging", "--as-of", "2026-12-20", "--json") == 0
    buckets = [row["bucket"] for row in captured_json(capsys)]
    assert buckets == ["current", "31_60", "61_90", "over_90"]
    assert run(db, "report", "nonconformance-aging", "--as-of", "2026-12-20") == 0
    assert capsys.readouterr().out.strip() == "(none)"
    forecast = run(
        db, "report", "due-forecast", "--as-of", "2027-01-01", "--months", "12", "--json"
    )
    assert forecast == 0
    assert captured_json(capsys) == []
    assert run(db, "report", "due-forecast", "--months", "0", "--json") == 2
    capsys.readouterr()
    history = run(db, "report", "instrument-history", "--instrument", "1", "--json")
    assert history == 0
    assert captured_json(capsys)[0]["job_code"] == "JOB-1"
    assert run(db, "report", "job-timeline", "--job", "1", "--json") == 0
    timeline = captured_json(capsys)
    assert timeline[0]["action"] == "job.create"
    assert run(db, "report", "job-timeline", "--job", "999", "--json") == 2
    capsys.readouterr()
    register = run(
        db,
        "report",
        "certificates",
        "--from",
        "2026-12-01",
        "--to",
        "2026-12-31",
        "--json",
    )
    assert register == 0
    assert captured_json(capsys) == []
    assert run(db, "report", "invoices", "--as-of", "2026-12-20", "--json") == 0
    assert captured_json(capsys) == []
    assert run(db, "report", "invoices", "--status", "bogus", "--json") == 2
    capsys.readouterr()
    assert run(db, "report", "promised-forecast", "--as-of", "2026-12-01", "--json") == 0
    assert captured_json(capsys) == []
    assert run(db, "report", "promised-forecast", "--weeks", "0", "--json") == 2
