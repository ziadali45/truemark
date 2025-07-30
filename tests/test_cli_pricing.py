"""Price list CLI commands."""

from pathlib import Path

import pytest

from helpers import cli_exit, cli_json, create_procedure_cli, quiet, seeded_cli


def test_price_list_cli_flow(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    seeded_cli(db, capsys)
    assert quiet(capsys, create_procedure_cli(db)) == 0
    created = cli_json(
        db,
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
        db,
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
    items = cli_json(db, capsys, "price-list", "items", "1")
    assert items[0]["price_cents"] == 13000
    changes = cli_json(db, capsys, "price-list", "changes", "1")
    assert changes[0]["procedure_code"] == "PROC-CAL"
    activated = cli_json(db, capsys, "price-list", "activate", "1", "--actor", "bob")
    assert activated["status"] == "active"
    resolved = cli_json(
        db, capsys, "price-list", "resolve", "--procedure", "1", "--on", "2027-06-01"
    )
    assert resolved["price_cents"] == 13000 and resolved["source"] == "price_list"
    # --on is optional; --as-of carries the resolution date instead.
    by_as_of = cli_json(
        db, capsys, "price-list", "resolve", "--procedure", "1", "--as-of", "2027-06-01"
    )
    assert by_as_of["price_cents"] == 13000
    listed = cli_json(db, capsys, "price-list", "list", "--status", "active")
    assert [row["code"] for row in listed] == ["PL-2027"]
    shown = cli_json(db, capsys, "price-list", "show", "1")
    assert shown["name"] == "2027 list"
    retired = cli_json(db, capsys, "price-list", "retire", "1", "--actor", "bob")
    assert retired["status"] == "retired"
    assert cli_exit(db, capsys, "price-list", "retire", "1", "--actor", "bob") == 1
