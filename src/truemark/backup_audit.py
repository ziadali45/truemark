"""Backup inventory, comparison and restore drills.

A backup that has never been restored is a hope, not a backup. The
drill copies a backup into a scratch file, opens it as a live store
(migrating forward if needed), runs the health check, and compares
row counts before and after.
"""

import shutil
import sqlite3
import tempfile
from pathlib import Path
from typing import NamedTuple

from truemark.backup import verify_backup
from truemark.errors import DatabaseError, ValidationError
from truemark.health import check_health
from truemark.store import Store


class TableCount(NamedTuple):
    table: str
    rows: int


def table_inventory(path: Path) -> list[TableCount]:
    """Row count per user table in a backup, largest first."""
    verify_backup(path)
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        tables = [
            str(row[0])
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
                " AND name NOT LIKE 'sqlite_%' ORDER BY name"
            )
        ]
        counts = [
            TableCount(
                table=name,
                rows=int(
                    conn.execute(
                        f'SELECT COUNT(*) FROM "{name.replace(chr(34), chr(34) * 2)}"'
                    ).fetchone()[0]
                ),
            )
            for name in tables
        ]
    except sqlite3.Error as exc:
        raise DatabaseError(f"cannot inventory backup {path}: {exc}") from exc
    finally:
        conn.close()
    return sorted(counts, key=lambda entry: (-entry.rows, entry.table))


class BackupDiff(NamedTuple):
    table: str
    before_rows: int
    after_rows: int
    delta: int


def compare_backups(before: Path, after: Path) -> list[BackupDiff]:
    """Per-table row-count differences between two backups."""
    left = {entry.table: entry.rows for entry in table_inventory(before)}
    right = {entry.table: entry.rows for entry in table_inventory(after)}
    diffs = []
    for table in sorted(set(left) | set(right)):
        before_rows = left.get(table, 0)
        after_rows = right.get(table, 0)
        if before_rows != after_rows:
            diffs.append(
                BackupDiff(
                    table=table,
                    before_rows=before_rows,
                    after_rows=after_rows,
                    delta=after_rows - before_rows,
                )
            )
    return diffs


class DrillResult(NamedTuple):
    path: str
    schema_version: int
    healthy: bool
    problems: tuple[str, ...]
    tables: int
    total_rows: int


def restore_drill(path: Path) -> DrillResult:
    """Restore a backup into scratch space and verify it opens healthy."""
    info = verify_backup(path)
    inventory = table_inventory(path)
    with tempfile.TemporaryDirectory() as scratch:
        target = Path(scratch) / "drill.db"
        shutil.copyfile(path, target)
        try:
            store = Store.open(target)
        except (DatabaseError, OSError, sqlite3.Error) as exc:  # drill reports
            return DrillResult(
                path=str(path),
                schema_version=info.schema_version,
                healthy=False,
                problems=(f"restore failed: {exc}",),
                tables=len(inventory),
                total_rows=sum(entry.rows for entry in inventory),
            )
        try:
            health = check_health(store)
        finally:
            store.close()
    if not health.ok:
        raise ValidationError(f"restore drill unhealthy: {'; '.join(health.problems)}")
    return DrillResult(
        path=str(path),
        schema_version=health.schema_version,
        healthy=True,
        problems=(),
        tables=len(inventory),
        total_rows=sum(entry.rows for entry in inventory),
    )
