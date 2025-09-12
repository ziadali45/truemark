"""Consumable and customer-asset CLI flows."""

from pathlib import Path

import pytest

from helpers import ACTOR, cli_json, run_cli


def test_consumable_and_customer_asset_cli(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run_cli(db, "init") == 0
    capsys.readouterr()
    create = ("consumable", "create", "--actor", ACTOR, "--code", "WIPE", "--name", "Wipes")
    created = cli_json(db, capsys, *create, "--unit", "pack", "--reorder-level", "5")
    assert created["code"] == "WIPE"
    receive = ("consumable", "receive", "1", "--actor", ACTOR, "--on", "2026-12-20")
    receive += ("--quantity", "10", "--unit-cost-cents", "150", "--expires-on", "2026-12-31")
    cli_json(db, capsys, *receive)
    issue = ("consumable", "issue", "1", "--actor", ACTOR, "--on", "2026-12-20")
    cli_json(db, capsys, *issue, "--quantity", "6")
    stock_rows = cli_json(db, capsys, "consumable", "stock")
    assert stock_rows[0]["balance"] == 4 and stock_rows[0]["value_cents"] == 600
    assert cli_json(db, capsys, "consumable", "low-stock")[0]["code"] == "WIPE"
    lots = cli_json(db, capsys, "consumable", "expiring", "--as-of", "2026-12-20")
    assert lots[0]["quantity_remaining"] == 4
    assert run_cli(db, *issue, "--quantity", "99") != 0
    capsys.readouterr()
    cli_json(db, capsys, "customer", "create", "--actor", ACTOR, "--code", "ACME", "--name", "Acme")
    snap_args = ("customer-asset", "snapshot-create", "--actor", ACTOR, "--code", "SNAP-1")
    snap = cli_json(db, capsys, *snap_args, "--customer", "1", "--on", "2026-12-20")
    assert snap["source"] == "recorded"
    declare = ("customer-asset", "declare", "1", "--actor", ACTOR, "--serial", "SN-9")
    cli_json(db, capsys, *declare, "--type", "caliper")
    lines = cli_json(db, capsys, "customer-asset", "reconcile", "1")
    assert lines[0]["kind"] == "missing_in_lab" and lines[0]["declared_type"] == "caliper"
    resolve = ("customer-asset", "resolve", "1", "--actor", ACTOR, "--serial", "SN-9")
    resolve += ("--kind", "missing_in_lab", "--resolution", "not ours", "--on", "2026-12-21")
    resolved = cli_json(db, capsys, *resolve)
    assert resolved["kind"] == "missing_in_lab"
