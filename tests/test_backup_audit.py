"""Backup inventory, comparison and restore drill."""

from pathlib import Path

from helpers import ACTOR, make_customer
from truemark.backup import create_backup
from truemark.backup_audit import compare_backups, restore_drill, table_inventory
from truemark.store import Store


def test_inventory_compare_and_drill(tmp_path: Path) -> None:
    db = tmp_path / "lab.db"
    with Store.open(db, create=True) as store:
        make_customer(store, code="CUST-B1")
        first = tmp_path / "first.db"
        create_backup(store, actor=ACTOR, destination=first)
        make_customer(store, code="CUST-B2")
        second = tmp_path / "second.db"
        create_backup(store, actor=ACTOR, destination=second)
    inventory = {entry.table: entry.rows for entry in table_inventory(second)}
    assert inventory["customers"] == 2
    diffs = {entry.table: entry.delta for entry in compare_backups(first, second)}
    assert diffs["customers"] == 1
    drill = restore_drill(second)
    assert drill.healthy
    assert drill.tables >= 20
    assert drill.total_rows > 0
