"""CLI uncertainty budget commands."""

from pathlib import Path

import pytest
from helpers import captured_json, run_cli


def seed_procedure(db: Path) -> None:
    run_cli(db, "init")
    run_cli(
        db,
        "procedure",
        "create",
        "--actor",
        "alice",
        "--code",
        "PROC-CAL",
        "--name",
        "Caliper calibration",
        "--type",
        "caliper",
        "--required-level",
        "3",
    )


def add_component_cli(db: Path, name: str, estimate: str, *extra: str) -> int:
    return run_cli(
        db,
        "procedure",
        "add-component",
        "--actor",
        "alice",
        "--procedure",
        "1",
        "--name",
        name,
        "--kind",
        "type_a",
        "--distribution",
        "normal",
        "--estimate",
        estimate,
        *extra,
    )


def test_budget_cli_flow(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    seed_procedure(db)
    assert add_component_cli(db, "repeatability", "0.03", "--degrees-of-freedom", "9") == 0
    assert add_component_cli(db, "reference", "0.04") == 0
    capsys.readouterr()
    assert run_cli(db, "procedure", "components", "--procedure", "1", "--json") == 0
    components = captured_json(capsys)
    assert [item["name"] for item in components] == ["reference", "repeatability"]
    assert run_cli(db, "procedure", "budget", "--procedure", "1", "--json") == 0
    budget = captured_json(capsys)
    assert budget["combined_standard_uncertainty"] == "0.05"
    assert budget["expanded_uncertainty_reported"] == "0.1"
    shares = {item["name"]: item["variance_share_percent"] for item in budget["components"]}
    assert shares == {"reference": "64", "repeatability": "36"}
    assert run_cli(db, "procedure", "budget", "--procedure", "1") == 0
    assert "U=0.10" in capsys.readouterr().out


def test_budget_cli_refusals(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    seed_procedure(db)
    assert run_cli(db, "procedure", "budget", "--procedure", "1") == 1
    assert "no uncertainty components" in capsys.readouterr().err
    assert add_component_cli(db, "repeatability", "0.03") == 0
    capsys.readouterr()
    assert (
        run_cli(
            db,
            "procedure",
            "budget",
            "--procedure",
            "1",
            "--coverage-factor",
            "0",
        )
        == 2
    )
    capsys.readouterr()
    assert run_cli(db, "procedure", "remove-component", "1", "--actor", "alice") == 0
    capsys.readouterr()
    assert run_cli(db, "procedure", "components", "--procedure", "1", "--json") == 0
    assert captured_json(capsys) == []
