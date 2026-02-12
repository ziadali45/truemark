"""CLI leaves for breach forecasting, balancing and replacement."""

from pathlib import Path

import pytest

from helpers import command_json, create_job_cli, quiet, run_command


def _seed_job_and_technician(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Seeded job plus a second technician for the balance leaves."""
    assert quiet(capsys, create_job_cli(db)) == 0
    code, _out = run_command(
        db, capsys, "technician create --actor alice --code T02 --name Jo --level 3"
    )
    assert code == 0


def test_sla_forecast_leaves(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = lab_db
    assert quiet(capsys, create_job_cli(db)) == 0
    rows = command_json(db, capsys, "sla breach-projection --as-of 2026-12-20")
    assert rows[0]["job_code"] == "JOB-1"
    assert rows[0]["risk"] == "unpromised"  # seeded job carries no promise
    risk = command_json(db, capsys, "sla customer-risk --as-of 2026-12-20")
    assert risk[0]["open_jobs"] == 1
    run = command_json(
        db, capsys, "sla forecast-record --actor alice --code FC-CLI --on 2026-12-20"
    )
    assert run["open_jobs"] == 1
    runs = command_json(db, capsys, "sla forecast-runs")
    assert [row["code"] for row in runs] == ["FC-CLI"]
    lines = command_json(db, capsys, f"sla forecast-lines {run['id']}")
    assert lines[0]["queue_position"] == 1
    accuracy = command_json(db, capsys, f"sla forecast-accuracy {run['id']}")
    assert accuracy["evaluated_jobs"] == 0


def test_schedule_balance_leaves(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = lab_db
    _seed_job_and_technician(db, capsys)
    balance = command_json(db, capsys, "schedule balance --as-of 2026-12-20")
    assert {row["technician_code"] for row in balance} == {"T01", "T02"}
    suggestions = command_json(db, capsys, "schedule rebalance-suggestions --as-of 2026-12-20")
    assert isinstance(suggestions, list)
    batch = command_json(
        db,
        capsys,
        "schedule rebalance-apply-suggested --actor alice --as-of 2026-12-20 --note weekly",
    )
    assert batch["applied"] + batch["skipped"] == len(suggestions)
    moves = command_json(db, capsys, "schedule rebalance-moves")
    assert len(moves) == batch["applied"]


def test_schedule_rebalance_apply_leaf(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = lab_db
    _seed_job_and_technician(db, capsys)
    move = command_json(
        db,
        capsys,
        "schedule rebalance-apply 1 --actor alice --to 2 --on 2026-12-20"
        " --note cover --override-guard",
    )
    assert move["to_technician_id"] == 2
    assert move["override_guard"] is True


def test_asset_replacement_leaves(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = lab_db
    asset = command_json(
        db,
        capsys,
        "asset acquire --actor alice --code BAL-1 --name Balance"
        " --category balance --cost 1000.00 --life-months 60 --on 2020-01-15",
    )
    scores = command_json(db, capsys, "asset replacement-scores --as-of 2026-01-15")
    assert scores[0]["asset_code"] == "BAL-1"
    schedule = command_json(db, capsys, "asset replacement-schedule --as-of 2026-01-15")
    assert schedule[0]["estimated_cost_cents"] == 100000
    budget = command_json(db, capsys, "asset replacement-budget --as-of 2026-01-15")
    assert budget[0]["cumulative_cents"] == 100000
    categories = command_json(db, capsys, "asset replacement-budget-categories --as-of 2026-01-15")
    assert categories[0]["category"] == "balance"
    plan = command_json(
        db,
        capsys,
        f"asset replacement-plan --actor alice --code RP-CLI --asset {asset['id']}"
        " --planned-on 2026-03-01 --budget 1100.00 --on 2026-01-15",
    )
    assert plan["status"] == "planned"
    plans = command_json(db, capsys, "asset replacement-plans --status planned")
    assert [row["code"] for row in plans] == ["RP-CLI"]
    approved = command_json(
        db,
        capsys,
        f"asset replacement-plan-transition {plan['id']} --actor alice"
        " --target approved --on 2026-01-20",
    )
    assert approved["status"] == "approved"
