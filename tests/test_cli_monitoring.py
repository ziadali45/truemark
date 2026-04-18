"""CLI leaves for intermediate checks and environmental alarms."""

from pathlib import Path

import pytest

from helpers import cli_exit, cli_json, drain, run_cli


def _argv(text: str) -> list[str]:
    return text.split()


def test_check_cli_flow(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    create = _argv(
        "check plan-create --actor alice --code CHK-GB --standard 1 "
        "--interval-days 30 --limit 0.01 --unit mm --method block "
        "--starts-on 2026-12-01"
    )
    plan = cli_json(lab_db, capsys, *create)
    assert plan["code"] == "CHK-GB" and plan["standard_id"] == 1
    assert cli_json(lab_db, capsys, "check", "plans")[0]["code"] == "CHK-GB"
    assert cli_json(lab_db, capsys, "check", "plan-show", "1")["interval_days"] == 30
    record = _argv(
        "check record --actor alice --plan 1 --on 2026-12-02 --measured 25.02 --expected 25"
    )
    recorded = cli_json(lab_db, capsys, *record)
    assert recorded["result"]["outcome"] == "fail" and recorded["quarantined"] is True
    assert cli_json(lab_db, capsys, "check", "results", "1")[0]["deviation"] == "0.02"
    due = cli_json(lab_db, capsys, "check", "due", "--as-of", "2026-12-03")
    assert due[0]["state"] == "quarantined" and due[0]["target"] == "standard STD-1"
    register = cli_json(lab_db, capsys, "check", "quarantines", "--status", "open")
    assert register[0]["opened_by"] == "alice"
    trend = cli_json(lab_db, capsys, "check", "trend", "--plan", "1")
    assert trend[0]["fails"] == 1 and trend[0]["quarantined"] is True
    summary = cli_json(lab_db, capsys, "check", "summary", "--as-of", "2026-12-03")
    assert summary["open_quarantines"] == 1 and summary["compliance_pct"] == "0"
    recheck = _argv(
        "check record --actor bob --plan 1 --on 2026-12-04 --measured 25.001 --expected 25"
    )
    released = cli_json(lab_db, capsys, *recheck)
    assert released["released"] is True and released["quarantined"] is False
    assert cli_exit(lab_db, capsys, "check", "plan-retire", "1", "--actor", "alice") == 0
    assert cli_json(lab_db, capsys, "check", "plans", "--active-only") == []
    assert cli_exit(lab_db, capsys, "check", "plan-activate", "1", "--actor", "alice") == 0


def test_check_cli_refusals(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    both_targets = _argv(
        "check plan-create --actor alice --code CHK-X --standard 1 --asset 1 "
        "--interval-days 7 --limit 1 --unit mm --method m --starts-on 2026-12-01"
    )
    assert run_cli(lab_db, *both_targets) != 0
    drain(capsys)
    assert cli_exit(lab_db, capsys, "check", "plan-show", "99") != 0


def test_alarm_cli_flow(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    create_rule = _argv(
        "environment alarm-rule-create --actor alice --code ALM-A "
        "--location lab-a --temp-max 24 --severity critical --sustained 2"
    )
    rule = cli_json(lab_db, capsys, *create_rule)
    assert rule["severity"] == "critical" and rule["sustained_count"] == 2
    assert cli_json(lab_db, capsys, "environment", "alarm-rules")[0]["code"] == "ALM-A"
    for on, temp in (("2026-12-01", "26"), ("2026-12-02", "25.5")):
        reading = _argv(
            f"environment record --actor alice --location lab-a "
            f"--temperature {temp} --humidity 45 --on {on}"
        )
        assert cli_exit(lab_db, capsys, *reading) == 0
    evaluated = cli_json(lab_db, capsys, "environment", "alarm-evaluate", "--actor", "alice")
    assert evaluated["opened"] == 1 and evaluated["events"][0]["status"] == "open"
    alarms = cli_json(lab_db, capsys, "environment", "alarms", "--status", "open")
    assert alarms[0]["location"] == "lab-a" and alarms[0]["breach_count"] == 2
    ack = _argv("environment alarm-ack 1 --actor bob --on 2026-12-02")
    assert cli_json(lab_db, capsys, *ack)["status"] == "acknowledged"
    summary = cli_json(lab_db, capsys, "environment", "alarm-summary", "--as-of", "2026-12-03")
    critical = [row for row in summary if row["bucket"] == "critical"]
    assert critical[0]["events"] == 1
    resolve = _argv("environment alarm-resolve 1 --actor bob --on 2026-12-03 --note HVAC-isolated")
    assert cli_json(lab_db, capsys, *resolve)["resolution"] == "manual"
    retire = _argv("environment alarm-rule-retire 1 --actor alice")
    assert cli_exit(lab_db, capsys, *retire) == 0
    assert cli_json(lab_db, capsys, "environment", "alarm-rules", "--active-only") == []
