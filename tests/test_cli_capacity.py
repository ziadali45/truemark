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
