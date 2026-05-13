"""Training-plan CLI leaves through the real entry point.

The flow test drives the reassessment gate end to end:
finishing is refused at the old level and accepted only
after a fresh assessment reaches the plan target.
"""

from pathlib import Path

import pytest

from helpers import cli_json, command_json, create_procedure_cli, quiet, run_command

OPEN = (
    "training-plan open --actor alice --technician 1 --code TP-CLI"
    " --instrument-type caliper --target-level 3 --mentor qa-lead"
    " --on 2026-06-01 --due-on 2026-09-01"
)


def _seed_gap(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert quiet(capsys, create_procedure_cli(db)) == 0
    recorded = command_json(
        db,
        capsys,
        "competency record --actor alice --technician 1 --instrument-type caliper"
        " --level 2 --assessed-on 2026-01-01 --expires-on 2027-01-01",
    )
    assert recorded["level"] == 2


def test_training_plan_cli_flow(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _seed_gap(lab_db, capsys)
    gaps = cli_json(lab_db, capsys, "training-plan", "gaps", "--as-of", "2026-06-01")
    assert [(row["demand_level"], row["gap"], row["has_open_plan"]) for row in gaps] == [
        (3, 1, False)
    ]
    opened = command_json(lab_db, capsys, OPEN)
    assert opened["code"] == "TP-CLI" and opened["baseline_level"] == 2
    items = cli_json(lab_db, capsys, "training-plan", "items", "1")
    assert [row["item_key"] for row in items] == [
        "theory-course",
        "supervised-practice",
        "reassessment",
    ]
    for key, evidence in (
        ("theory-course", "TC-2"),
        ("supervised-practice", "MS-7"),
        ("reassessment", "booked"),
    ):
        done = command_json(
            lab_db,
            capsys,
            f"training-plan complete 1 --actor alice --item-key {key}"
            f" --evidence {evidence} --on 2026-08-01",
        )
        assert done["status"] == "done"
    refused, _out = run_command(
        lab_db, capsys, "training-plan finish 1 --actor alice --on 2026-08-02 --note ready"
    )
    assert refused == 1
    command_json(
        lab_db,
        capsys,
        "competency record --actor alice --technician 1 --instrument-type caliper"
        " --level 3 --assessed-on 2026-08-03 --expires-on 2027-08-03",
    )
    finished = command_json(
        lab_db, capsys, "training-plan finish 1 --actor alice --on 2026-08-04 --note closed"
    )
    assert finished["status"] == "completed"


def test_training_plan_register_leaves(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _seed_gap(lab_db, capsys)
    command_json(lab_db, capsys, OPEN)
    shown = cli_json(lab_db, capsys, "training-plan", "show", "1")
    assert shown["mentor"] == "qa-lead"
    progress = cli_json(lab_db, capsys, "training-plan", "progress", "1", "--as-of", "2026-06-02")
    assert progress["next_item"] == "theory-course" and progress["score_pct"] == 0
    overdue = cli_json(lab_db, capsys, "training-plan", "overdue", "--as-of", "2026-09-11")
    assert [(row["code"], row["days_overdue"]) for row in overdue] == [("TP-CLI", 10)]
    summary = cli_json(lab_db, capsys, "training-plan", "summary", "--as-of", "2026-09-11")
    assert summary["open_plans"] == 1 and summary["gaps_with_plan"] == 1
    listed = cli_json(lab_db, capsys, "training-plan", "list", "--status", "open")
    assert [row["code"] for row in listed] == ["TP-CLI"]
    cancelled = command_json(
        lab_db, capsys, "training-plan cancel 1 --actor alice --on 2026-09-12 --note moved"
    )
    assert cancelled["status"] == "cancelled"
