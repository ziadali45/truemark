"""Price list CLI commands."""

from pathlib import Path

import pytest

from helpers import (
    cli_exit,
    cli_json,
    command_json,
    create_contract_cli,
    create_procedure_cli,
    quiet,
)


def test_price_list_cli_flow(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert quiet(capsys, create_procedure_cli(lab_db)) == 0
    created = cli_json(
        lab_db,
        capsys,
        "price-list",
        "create",
        "--actor",
        "alice",
        "--code",
        "PL-2027",
        "--name",
        "2027 list",
        "--effective-from",
        "2027-01-01",
    )
    assert created["status"] == "draft"
    priced = cli_json(
        lab_db,
        capsys,
        "price-list",
        "set-price",
        "1",
        "--actor",
        "alice",
        "--procedure",
        "1",
        "--price",
        "130.00",
    )
    assert priced["price_cents"] == 13000
    items = cli_json(lab_db, capsys, "price-list", "items", "1")
    assert items[0]["price_cents"] == 13000
    changes = cli_json(lab_db, capsys, "price-list", "changes", "1")
    assert changes[0]["procedure_code"] == "PROC-CAL"
    activated = cli_json(lab_db, capsys, "price-list", "activate", "1", "--actor", "bob")
    assert activated["status"] == "active"
    resolved = cli_json(
        lab_db, capsys, "price-list", "resolve", "--procedure", "1", "--on", "2027-06-01"
    )
    assert resolved["price_cents"] == 13000 and resolved["source"] == "price_list"
    # --on is optional; --as-of carries the resolution date instead.
    by_as_of = cli_json(
        lab_db, capsys, "price-list", "resolve", "--procedure", "1", "--as-of", "2027-06-01"
    )
    assert by_as_of["price_cents"] == 13000
    listed = cli_json(lab_db, capsys, "price-list", "list", "--status", "active")
    assert [row["code"] for row in listed] == ["PL-2027"]
    shown = cli_json(lab_db, capsys, "price-list", "show", "1")
    assert shown["name"] == "2027 list"
    retired = cli_json(lab_db, capsys, "price-list", "retire", "1", "--actor", "bob")
    assert retired["status"] == "retired"
    assert cli_exit(lab_db, capsys, "price-list", "retire", "1", "--actor", "bob") == 1


def test_escalation_clause_cli_flow(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert quiet(capsys, create_procedure_cli(lab_db)) == 0
    assert quiet(capsys, create_contract_cli(lab_db)) == 0
    clause = command_json(
        lab_db,
        capsys,
        "contract escalation-create --actor alice --code ESC-CLI --contract 1 "
        "--index-name CPI --percent 8 --cap-percent 5 --on 2027-01-01",
    )
    assert clause["percent"] == "8"
    assert clause["cap_percent"] == "5"
    create_list = "price-list create --actor alice --code PL-ESC --name Draft"
    command_json(lab_db, capsys, create_list + " --effective-from 2027-01-01")
    command_json(
        lab_db, capsys, "price-list set-price 1 --actor alice --procedure 1 --price 100.00"
    )
    preview = command_json(lab_db, capsys, "contract escalation-preview 1 --price-list 1")
    assert preview[0]["new_price_cents"] == 10500
    assert preview[0]["capped"] is True
    items = command_json(lab_db, capsys, "price-list items 1")
    assert items[0]["price_cents"] == 10000
    applied = command_json(
        lab_db, capsys, "contract escalation-apply 1 --actor alice --price-list 1 --on 2027-01-15"
    )
    assert applied["total_after_cents"] == 10500
    listed = command_json(lab_db, capsys, "contract escalation-list --contract 1")
    assert [row["code"] for row in listed] == ["ESC-CLI"]
    retired = command_json(lab_db, capsys, "contract escalation-retire 1 --actor alice")
    assert retired["status"] == "retired"
