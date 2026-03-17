"""CLI leaves for transfer pricing, uncertainty studies, backup drills."""

from pathlib import Path

import pytest

from helpers import cli_exit, cli_json

Capsys = pytest.CaptureFixture[str]


def test_transfer_pricing_cli_flow(lab_db: Path, capsys: Capsys) -> None:
    for code, name in (("CAI-1", "Cairo"), ("ALX-1", "Alexandria")):
        argv = ("branch", "create", "--actor", "alice", "--code", code, "--name", name)
        assert cli_exit(lab_db, capsys, *argv) == 0
    rule_argv = (
        "branch",
        "tp-rule-create",
        "--actor",
        "alice",
        "--code",
        "TP-1",
        "--from-branch",
        "1",
        "--to-branch",
        "2",
        "--kind",
        "calibration",
        "--markup-bps",
        "1000",
        "--fee",
        "5.00",
        "--on",
        "2026-01-01",
    )
    rule = cli_json(lab_db, capsys, *rule_argv)
    assert rule["markup_bps"] == 1000 and rule["fixed_fee_cents"] == 500
    charge_argv = (
        "branch",
        "tp-charge",
        "--actor",
        "alice",
        "--code",
        "TC-1",
        "--kind",
        "calibration",
        "--from-branch",
        "1",
        "--to-branch",
        "2",
        "--base",
        "200.00",
        "--on",
        "2026-03-01",
    )
    charge = cli_json(lab_db, capsys, *charge_argv)
    assert charge["total_cents"] == 22500
    assert cli_json(lab_db, capsys, "branch", "tp-rules")[0]["code"] == "TP-1"
    assert cli_json(lab_db, capsys, "branch", "tp-charges")[0]["status"] == "issued"
    period = ("--starts-on", "2026-03-01", "--ends-on", "2026-03-31")
    settlement = cli_json(lab_db, capsys, "branch", "tp-settlement", *period)
    assert settlement[0]["outstanding_cents"] == 22500
    nets = cli_json(lab_db, capsys, "branch", "tp-nets", *period)
    assert nets[0]["net_payer_code"] == "ALX-1"
    settle_argv = ("branch", "tp-settle", "1", "--actor", "bob", "--on", "2026-03-15")
    assert cli_json(lab_db, capsys, *settle_argv)["status"] == "settled"
    retire_argv = ("branch", "tp-rule-deactivate", "1", "--actor", "alice")
    assert cli_json(lab_db, capsys, *retire_argv)["active"] is False


def test_uncertainty_study_cli_flow(lab_db: Path, capsys: Capsys) -> None:
    create_argv = (
        "method-validation",
        "study-create",
        "--actor",
        "alice",
        "--code",
        "US-CLI",
        "--title",
        "Caliper study",
        "--measurand",
        "length",
        "--unit",
        "mm",
        "--method-ref",
        "PROC-CAL",
        "--target",
        "0.10",
        "--max-bias",
        "0.02",
        "--max-rsd",
        "20",
        "--min-observations",
        "3",
        "--on",
        "2026-12-01",
    )
    assert cli_json(lab_db, capsys, *create_argv)["status"] == "planned"
    for label, estimate in (("R1", "0.08"), ("R2", "0.09"), ("R3", "0.10")):
        observe_argv = (
            "method-validation",
            "study-observe",
            "1",
            "--actor",
            "alice",
            "--label",
            label,
            "--estimate",
            estimate,
            "--bias",
            "0.01",
            "--on",
            "2026-12-05",
        )
        assert cli_json(lab_db, capsys, *observe_argv)["label"] == label
    assessment = cli_json(lab_db, capsys, "method-validation", "study-assessment", "1")
    assert assessment["verdict"] == "pass"
    observations = cli_json(lab_db, capsys, "method-validation", "study-observations", "1")
    assert len(observations) == 3
    submit_argv = (
        "method-validation",
        "study-submit",
        "1",
        "--actor",
        "alice",
        "--on",
        "2026-12-07",
    )
    assert cli_json(lab_db, capsys, *submit_argv)["status"] == "in_review"
    signoff_argv = (
        "method-validation",
        "study-signoff",
        "1",
        "--actor",
        "qm",
        "--outcome",
        "approved",
        "--on",
        "2026-12-08",
        "--conclusion",
        "Criteria met",
    )
    assert cli_json(lab_db, capsys, *signoff_argv)["status"] == "approved"
    assert cli_json(lab_db, capsys, "method-validation", "studies")[0]["code"] == "US-CLI"
    summary_argv = ("method-validation", "study-summary", "--as-of", "2026-12-20")
    summary = cli_json(lab_db, capsys, *summary_argv)
    assert {row["status"]: row["studies"] for row in summary}["approved"] == 1


def test_backup_verification_cli_flow(lab_db: Path, capsys: Capsys) -> None:
    create_argv = (
        "backup",
        "verify-schedule-create",
        "--actor",
        "alice",
        "--code",
        "BV-CLI",
        "--label",
        "Nightly NAS",
        "--location",
        "/mnt/nas",
        "--cadence-days",
        "30",
        "--on",
        "2026-12-01",
    )
    assert cli_json(lab_db, capsys, *create_argv)["cadence_days"] == 30
    drill_argv = (
        "backup",
        "drill-record",
        "1",
        "--actor",
        "alice",
        "--outcome",
        "passed",
        "--on",
        "2026-12-10",
        "--schema-version",
        "94",
        "--duration-minutes",
        "9",
    )
    assert cli_json(lab_db, capsys, *drill_argv)["outcome"] == "passed"
    assert cli_json(lab_db, capsys, "backup", "verify-schedules")[0]["code"] == "BV-CLI"
    assert cli_json(lab_db, capsys, "backup", "drills")[0]["schema_version"] == 94
    due = cli_json(lab_db, capsys, "backup", "verify-due", "--as-of", "2027-01-20")
    assert due[0]["state"] == "overdue" and due[0]["days_overdue"] == 11
    alerts = cli_json(lab_db, capsys, "backup", "verify-overdue", "--as-of", "2027-01-20")
    assert [row["schedule_code"] for row in alerts] == ["BV-CLI"]
    summary = cli_json(lab_db, capsys, "backup", "verify-summary", "--as-of", "2027-01-20")
    assert {row["state"]: row["schedules"] for row in summary}["overdue"] == 1
    retire_argv = ("backup", "verify-schedule-deactivate", "1", "--actor", "alice")
    assert cli_json(lab_db, capsys, *retire_argv)["active"] is False
