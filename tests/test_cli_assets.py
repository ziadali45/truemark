"""Asset commands through the CLI."""

from pathlib import Path

import pytest

from helpers import cli_json


def test_asset_flow(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    asset = cli_json(
        lab_db,
        capsys,
        "asset",
        "acquire",
        "--actor",
        "alice",
        "--code",
        "AST-1",
        "--name",
        "CMM",
        "--category",
        "dimensional",
        "--cost",
        "12000.00",
        "--life-months",
        "60",
        "--on",
        "2026-01-15",
    )
    assert asset["cost_cents"] == 1200000
    assert asset["status"] == "in_service"
    moved = cli_json(
        lab_db,
        capsys,
        "asset",
        "transition",
        "1",
        "--actor",
        "alice",
        "--target",
        "maintenance",
        "--on",
        "2026-06-01",
        "--cost",
        "500.00",
    )
    assert moved["status"] == "maintenance"
    events = cli_json(lab_db, capsys, "asset", "events", "1")
    assert [event["kind"] for event in events] == ["acquired", "maintenance_start"]
    register = cli_json(lab_db, capsys, "asset", "register", "--as-of", "2026-06-01")
    assert register["maintenance"] == 1
    assert register["maintenance_cost_cents"] == 50000
    rows = cli_json(lab_db, capsys, "asset", "list", "--status", "maintenance")
    assert [row["code"] for row in rows] == ["AST-1"]
