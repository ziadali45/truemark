"""Capacity what-if CLI leaves through the real entry point."""

from pathlib import Path

import pytest

from helpers import cli_json, command_json, create_job_cli

Capsys = pytest.CaptureFixture[str]


def _tight_scenario_cli(db: Path, capsys: Capsys) -> None:
    create_job_cli(db)
    capsys.readouterr()
    command_json(db, capsys, "technician capacity 1 --actor alice --minutes 20")
    command_json(
        db,
        capsys,
        "forecast scenario-create --actor alice --code SIM-CLI"
        " --starts-on 2027-01-06 --horizon-weeks 4",
    )


def test_inverse_questions_cli(lab_db: Path, capsys: Capsys) -> None:
    _tight_scenario_cli(lab_db, capsys)
    breakeven = cli_json(lab_db, capsys, "capacity", "breakeven", "1")
    assert breakeven["breakeven_multiplier"] == "0.68"
    assert breakeven["base_breach_weeks"] == 1
    required = cli_json(lab_db, capsys, "capacity", "required-minutes", "1")
    assert required["extra_minutes_per_week"] == 10
    cut = cli_json(lab_db, capsys, "capacity", "demand-cut", "1")
    assert cut["required_demand_cut_pct"] == "31.7"
    levers = cli_json(lab_db, capsys, "capacity", "levers", "1")
    assert levers[0]["lever"] == "base" and levers[0]["breach_weeks"] == 1
    assert levers[1]["lever"] == "+1 technician" and levers[1]["breach_weeks"] == 0


def test_saved_plan_cli_flow(lab_db: Path, capsys: Capsys) -> None:
    _tight_scenario_cli(lab_db, capsys)
    plan = command_json(
        lab_db,
        capsys,
        "capacity plan-create --actor alice --code PLAN-OT --scenario 1"
        " --name Overtime --extra 10 --on 2027-01-07",
    )
    assert plan["status"] == "draft" and plan["extra_minutes_per_week"] == 10
    shown = cli_json(lab_db, capsys, "capacity", "plan-show", "1")
    assert shown["code"] == "PLAN-OT"
    evaluated = cli_json(lab_db, capsys, "capacity", "plan-evaluate", "1")
    assert evaluated["clears"] is True and evaluated["breach_delta_weeks"] == -1
    listed = cli_json(lab_db, capsys, "capacity", "plans", "--scenario", "1")
    assert [row["code"] for row in listed] == ["PLAN-OT"]
    compared = cli_json(lab_db, capsys, "capacity", "plan-compare", "1")
    assert compared[0]["plan_code"] == "PLAN-OT" and compared[0]["clears"] is True
    adopted = command_json(
        lab_db, capsys, "capacity plan-adopt 1 --actor alice --on 2027-01-08 --note clears"
    )
    assert adopted["status"] == "adopted"
    assert cli_json(lab_db, capsys, "capacity", "plans", "--status", "adopted")[0]["id"] == 1
    weak = command_json(
        lab_db,
        capsys,
        "capacity plan-create --actor alice --code PLAN-WEAK --scenario 1"
        " --name Weak --available-pct 10",
    )
    discarded = command_json(
        lab_db, capsys, "capacity plan-discard 2 --actor alice --note not-enough"
    )
    assert weak["code"] == "PLAN-WEAK" and discarded["status"] == "discarded"


def test_staffing_ramp_cli(lab_db: Path, capsys: Capsys) -> None:
    _tight_scenario_cli(lab_db, capsys)
    outcome = command_json(lab_db, capsys, "capacity ramp 1 --extra 10 --start 1 --ramp 1")
    assert outcome["clears"] is True and outcome["total_extra_minutes"] == 40
    gradual = command_json(lab_db, capsys, "capacity ramp 1 --extra 10 --start 1 --ramp 2")
    assert gradual["clears"] is False and gradual["breach_weeks"] == 1
    weeks = command_json(lab_db, capsys, "capacity ramp-weeks 1 --extra 10 --start 2 --ramp 2")
    assert [row["extra_minutes"] for row in weeks] == [0, 5, 10, 10]
    latest = command_json(lab_db, capsys, "capacity latest-start 1 --extra 10 --ramp 1")
    assert latest["latest_start_week"] == 1 and latest["clears"] is True
    never = command_json(lab_db, capsys, "capacity latest-start 1 --extra 5 --ramp 1")
    assert never["latest_start_week"] is None and never["clears"] is False


def test_scenario_comparison_cli(lab_db: Path, capsys: Capsys) -> None:
    _tight_scenario_cli(lab_db, capsys)
    command_json(
        lab_db,
        capsys,
        "forecast scenario-create --actor alice --code SIM-STAFFED"
        " --starts-on 2027-01-06 --horizon-weeks 4"
        " --extra-technicians 1 --extra-minutes 2400",
    )
    compared = command_json(lab_db, capsys, "capacity scenario-compare --left 1 --right 2")
    assert compared["winner"] == "SIM-STAFFED"
    ranking = cli_json(lab_db, capsys, "capacity", "scenario-ranking")
    assert [row["code"] for row in ranking] == ["SIM-STAFFED", "SIM-CLI"]
    weeks = command_json(lab_db, capsys, "capacity scenario-weeks --left 1 --right 2")
    assert weeks[0]["backlog_delta_minutes"] == -10
    portfolio = cli_json(lab_db, capsys, "capacity", "portfolio")
    assert portfolio["scenarios"] == 2 and portfolio["clearing"] == 1
    effectiveness = cli_json(lab_db, capsys, "capacity", "plan-effectiveness", "1")
    assert effectiveness == []
    flip = cli_json(lab_db, capsys, "capacity", "winner-flip", "--left", "1", "--right", "2")
    assert flip["verdict"]
    plans = cli_json(lab_db, capsys, "capacity", "plan-portfolio")
    assert len(plans) == 2
    headroom = cli_json(lab_db, capsys, "capacity", "headroom")
    assert len(headroom) == 2
    peaks = cli_json(lab_db, capsys, "capacity", "peak-weeks")
    assert len(peaks) == 2
