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
