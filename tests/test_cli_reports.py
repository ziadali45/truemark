from pathlib import Path

import pytest

from helpers import cli_exit, cli_json, create_invoice_cli, issue_certificate_cli, quiet
from helpers import run_cli as run
from test_cli_certificates import complete_job


def test_due_summary_and_audit(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = lab_db
    complete_job(db)
    quiet(capsys, issue_certificate_cli(db))
    due = cli_json(db, capsys, "due", "--as-of", "2027-12-01", "--within-days", "30")
    assert due[0]["code"] == "CAL-1"
    assert due[0]["days_until_due"] == 9
    assert due[0]["overdue"] is False
    summary = cli_json(db, capsys, "summary", "--as-of", "2026-12-20")
    assert summary["completed_jobs"] == 1
    assert summary["certificates_issued"] == 1
    assert summary["average_turnaround_days"] == 9.0
    assert summary["pass_rate_percent"] == 100.0
    entries = cli_json(db, capsys, "audit", "--entity-type", "certificate")
    assert entries[0]["action"] == "certificate.issue"
    assert entries[0]["actor"] == "alice"


def test_revenue_report_cli(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = lab_db
    quiet(capsys, complete_job(db))
    assert quiet(capsys, create_invoice_cli(db)) == 0
    issued = cli_exit(
        db,
        capsys,
        "invoice",
        "transition",
        "1",
        "--actor",
        "alice",
        "--to",
        "issued",
        "--on",
        "2026-12-12",
    )
    assert issued == 0
    rows = cli_json(
        db, capsys, "report", "revenue-customer", "--from", "2026-12-01", "--to", "2026-12-31"
    )
    assert rows[0]["customer_code"] == "ACME"
    assert rows[0]["revenue_cents"] == 15000
    period = cli_json(
        db, capsys, "report", "revenue-period", "--from", "2026-12-01", "--to", "2026-12-31"
    )
    assert period[0]["period"] == "2026-12"
    bad = run(
        db, "report", "revenue-period", "--from", "2027-01-01", "--to", "2026-12-01", "--json"
    )
    assert bad == 2


def test_standard_usage_cli(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = lab_db
    quiet(capsys, complete_job(db))
    rows = cli_json(db, capsys, "report", "standard-usage")
    assert rows[0]["code"] == "STD-1"
    assert rows[0]["completed_jobs"] == 1
    assert run(db, "report", "standard-usage") == 0
    assert "STD-1" in capsys.readouterr().out


def test_operations_report_cli(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = lab_db
    quiet(capsys, complete_job(db))
    assert cli_json(db, capsys, "report", "technicians")[0]["completed_jobs"] == 1
    assert cli_json(db, capsys, "report", "customers", "--as-of", "2026-12-20")[0]["code"] == "ACME"
    aging = cli_json(db, capsys, "report", "invoice-aging", "--as-of", "2026-12-20")
    assert [row["bucket"] for row in aging] == ["current", "31_60", "61_90", "over_90"]
    assert run(db, "report", "nonconformance-aging", "--as-of", "2026-12-20") == 0
    assert capsys.readouterr().out.strip() == "(none)"
    assert (
        cli_json(db, capsys, "report", "due-forecast", "--as-of", "2027-01-01", "--months", "12")
        == []
    )
    assert cli_exit(db, capsys, "report", "due-forecast", "--months", "0", "--json") == 2
    history = cli_json(db, capsys, "report", "instrument-history", "--instrument", "1")
    assert history[0]["job_code"] == "JOB-1"
    timeline = cli_json(db, capsys, "report", "job-timeline", "--job", "1")
    assert timeline[0]["action"] == "job.create"
    assert cli_exit(db, capsys, "report", "job-timeline", "--job", "999", "--json") == 2
    register = cli_json(
        db, capsys, "report", "certificates", "--from", "2026-12-01", "--to", "2026-12-31"
    )
    assert register == []
    assert cli_json(db, capsys, "report", "invoices", "--as-of", "2026-12-20") == []
    assert cli_exit(db, capsys, "report", "invoices", "--status", "bogus", "--json") == 2
    assert cli_json(db, capsys, "report", "promised-forecast", "--as-of", "2026-12-01") == []
    assert run(db, "report", "promised-forecast", "--weeks", "0", "--json") == 2
