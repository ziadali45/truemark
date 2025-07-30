"""Budget template CLI through the real entry point."""

from pathlib import Path

import pytest

from helpers import cli_exit, cli_json, create_procedure_cli, seeded_cli


def test_budget_template_cli_flow(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    seeded_cli(db, capsys)
    create_procedure_cli(db)
    capsys.readouterr()

    def bt(*argv: str) -> dict[str, object]:
        result: dict[str, object] = cli_json(db, capsys, "budget-template", *argv)
        return result

    created = bt(
        "create",
        "--actor",
        "alice",
        "--code",
        "LEN-MM-300",
        "--parameter",
        "length",
        "--unit",
        "mm",
        "--range-low",
        "0",
        "--range-high",
        "300",
    )
    assert created["status"] == "draft"
    bt(
        "add-component",
        "1",
        "--actor",
        "alice",
        "--name",
        "repeatability",
        "--kind",
        "type_a",
        "--distribution",
        "normal",
        "--estimate",
        "0.03",
    )
    # The creator cannot approve their own template; bob can.
    refused = cli_exit(
        db, capsys, "budget-template", "approve", "1", "--actor", "alice", "--on", "2026-12-20"
    )
    assert refused == 1
    assert bt("approve", "1", "--actor", "bob", "--on", "2026-12-20")["approved_by"] == "bob"
    assert bt("evaluate", "1")["expanded_uncertainty"] == "0.06"
    applied = bt("apply", "1", "--actor", "alice", "--procedure", "1", "--on", "2026-12-21")
    assert applied["components_copied"] == 1
    listing = cli_json(db, capsys, "budget-template", "list", "--parameter", "length")
    assert [row["code"] for row in listing] == ["LEN-MM-300"]
    assert cli_json(db, capsys, "budget-template", "coverage")[0]["approved_templates"] == 1
    found = cli_json(
        db,
        capsys,
        "budget-template",
        "for-value",
        "--parameter",
        "length",
        "--unit",
        "mm",
        "--value",
        "250",
    )
    assert [row["code"] for row in found] == ["LEN-MM-300"]
    applications = cli_json(db, capsys, "budget-template", "applications", "--procedure", "1")
    assert len(applications) == 1
