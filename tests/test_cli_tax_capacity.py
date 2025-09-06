"""CLI flows for tax jurisdictions and capacity simulation."""

from pathlib import Path

import pytest

from helpers import cli_exit, cli_json, seeded_cli

Capsys = pytest.CaptureFixture[str]


def test_tax_jurisdiction_cli_flow(db: Path, capsys: Capsys) -> None:
    seeded_cli(db, capsys)
    argv = ["tax", "jurisdiction-create", "--actor", "alice", "--code", "EG-CAI", "--name", "Cairo"]
    jur = cli_json(db, capsys, *argv)
    assert jur["code"] == "EG-CAI" and jur["active"] is True
    argv = ["tax", "rate-add", "--actor", "alice", "--jurisdiction", "1", "--kind", "standard"]
    rate = cli_json(db, capsys, *argv, "--rate", "14", "--from", "2026-01-01")
    assert rate["rate_pct"] == "14"
    rates = cli_json(db, capsys, "tax", "rates", "--jurisdiction", "1")
    assert [row["kind"] for row in rates] == ["standard"]
    argv = ["tax", "profile-set", "--actor", "alice", "--customer", "1", "--jurisdiction", "1"]
    profile = cli_json(
        db, capsys, *argv, "--exemption-ref", "EX-1", "--exemption-expires", "2026-06-30"
    )
    assert profile["exemption_ref"] == "EX-1"
    shown = cli_json(db, capsys, "tax", "profile", "--customer", "1")
    assert shown["jurisdiction_id"] == 1
    argv = ["tax", "preview", "--customer", "1", "--on", "2026-12-01", "--subtotal-cents", "10000"]
    preview = cli_json(db, capsys, *argv)
    assert preview["rate_pct"] == "14" and preview["tax_cents"] == 1400
    assert preview["exemption_expired"] is True and preview["jurisdiction_code"] == "EG-CAI"
    report = cli_json(db, capsys, "tax", "report", "--from", "2026-01-01", "--to", "2026-12-31")
    assert report == []
    listed = cli_json(db, capsys, "tax", "jurisdictions", "--active-only")
    assert [row["code"] for row in listed] == ["EG-CAI"]
    off = cli_json(db, capsys, "tax", "jurisdiction-deactivate", "1", "--actor", "alice")
    assert off["active"] is False
    on = cli_json(db, capsys, "tax", "jurisdiction-activate", "1", "--actor", "alice")
    assert on["active"] is True
    assert cli_exit(db, capsys, "tax", "profile", "--customer", "99") != 0


def test_capacity_simulation_cli_flow(db: Path, capsys: Capsys) -> None:
    seeded_cli(db, capsys)
    argv = ["forecast", "scenario-create", "--actor", "alice", "--code", "SIM-CLI"]
    scenario = cli_json(db, capsys, *argv, "--starts-on", "2027-01-04", "--horizon-weeks", "4")
    assert scenario["demand_source"] == "open_jobs" and scenario["demand_multiplier"] == "1"
    listed = cli_json(db, capsys, "forecast", "scenarios")
    assert [row["code"] for row in listed] == ["SIM-CLI"]
    shown = cli_json(db, capsys, "forecast", "scenario", "1")
    assert shown["horizon_weeks"] == 4
    argv = ["forecast", "simulate", "1", "--actor", "alice", "--on", "2027-01-02"]
    run = cli_json(db, capsys, *argv)
    assert run["total_available_minutes"] == 9600 and run["final_backlog_minutes"] == 0
    boosted = cli_json(db, capsys, *argv, "--multiplier", "2")
    assert boosted["demand_multiplier"] == "2"
    runs = cli_json(db, capsys, "forecast", "runs", "1")
    assert [row["id"] for row in runs] == [1, 2]
    weeks = cli_json(db, capsys, "forecast", "run-weeks", "1")
    assert len(weeks) == 4 and weeks[0]["available_minutes"] == 2400
    comparison = cli_json(db, capsys, "forecast", "compare-runs", "--left", "1", "--right", "2")
    assert comparison["left_run_id"] == 1 and "verdict" in comparison
    rows = cli_json(db, capsys, "forecast", "sensitivity", "1", "--multipliers", "0.5,1,1.5")
    assert [row["multiplier"] for row in rows] == ["0.5", "1", "1.5"]
    argv = ["forecast", "simulate", "99", "--actor", "a", "--on", "2027-01-02"]
    assert cli_exit(db, capsys, *argv) != 0


def test_lab_default_rate_cli(db: Path, capsys: Capsys) -> None:
    seeded_cli(db, capsys)
    shown = cli_json(db, capsys, "tax", "rate", "--actor", "alice")
    assert shown["tax_rate_pct"] == "0"
    set_rate = cli_json(db, capsys, "tax", "rate", "--actor", "alice", "--rate", "14")
    assert set_rate["tax_rate_pct"] == "14"
