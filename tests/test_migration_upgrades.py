"""Upgrade path: old-schema databases reach current intact.

Each test builds a database exactly as an old release left it,
then opens it with the current store, which must apply every
later migration, preserve rows, and leave integrity clean.
"""

import sqlite3
from pathlib import Path

import pytest

from truemark.schema import MIGRATIONS
from truemark.store import Store, migration_statements

CURRENT = len(MIGRATIONS)


def build_old(path: Path, version: int) -> None:
    """A database frozen at ``version`` with era-appropriate rows."""
    conn = sqlite3.connect(path)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute(
        "CREATE TABLE schema_migrations "
        "(version INTEGER PRIMARY KEY, name TEXT NOT NULL, applied_at TEXT NOT NULL)"
    )
    for number, name, sql in MIGRATIONS[:version]:
        for statement in migration_statements(sql):
            conn.execute(statement)
        conn.execute(
            "INSERT INTO schema_migrations VALUES (?, ?, '2025-01-01T00:00:00+00:00')",
            (number, name),
        )
    # One row per era, written with only the columns that era had:
    # a certificate seeded at version 9 has no status column yet,
    # so the version 25 table rebuild must supply its default.
    seeded = (
        (
            1,
            "INSERT INTO audit_entries (actor, action, entity_type, entity_id, detail,"
            " created_at) VALUES ('alice', 'customer.create', 'customer', 1, 'ACME',"
            " '2025-01-01T00:00:00+00:00')",
        ),
        (2, "INSERT INTO customers (code, name) VALUES ('ACME', 'Acme Manufacturing')"),
        (
            5,
            "INSERT INTO instruments (customer_id, code, description, serial,"
            " interval_months) VALUES (1, 'CAL-1', 'Caliper', 'SN-1', 12)",
        ),
        (
            6,
            "INSERT INTO calibration_jobs (code, instrument_id, received_on, price_cents)"
            " VALUES ('JOB-1', 1, '2025-02-01', 15000)",
        ),
        (
            9,
            "INSERT INTO certificates (job_id, number, issued_on, issued_by, result,"
            " next_due_on) VALUES (1, 'CERT-1', '2025-02-10', 'alice', 'pass', '2026-02-10')",
        ),
        (
            41,
            "INSERT INTO subcontractors (code, name, accreditation)"
            " VALUES ('EXT-1', 'External Lab', 'ISO 17025')",
        ),
        (
            55,
            "INSERT INTO price_lists (code, name, effective_from, created_by)"
            " VALUES ('PL-1', '2025 list', '2025-01-01', 'alice')",
        ),
        (
            80,
            "INSERT INTO method_validations (code, title, method_ref, planned_on)"
            " VALUES ('MV-1', 'Mass method', 'SOP-9', '2025-03-01')",
        ),
    )
    for seeded_at, insert in seeded:
        if version >= seeded_at:
            conn.execute(insert)
    conn.commit()
    conn.close()


def scalar(store: Store, sql: str) -> object:
    row = store.query_one(sql)
    assert row is not None, sql
    return row[0]


# Rows seeded at each era and the value that must survive upgrade.
PRESERVED = (
    (2, "SELECT name FROM customers WHERE code = 'ACME'", "Acme Manufacturing"),
    (6, "SELECT price_cents FROM calibration_jobs WHERE code = 'JOB-1'", 15000),
    (9, "SELECT status FROM certificates WHERE number = 'CERT-1'", "current"),
    (9, "SELECT decision_rule FROM certificates WHERE number = 'CERT-1'", "guard_band"),
    (41, "SELECT accreditation FROM subcontractors WHERE code = 'EXT-1'", "ISO 17025"),
    (55, "SELECT status FROM price_lists WHERE code = 'PL-1'", "draft"),
    (80, "SELECT status FROM method_validations WHERE code = 'MV-1'", "planned"),
)


def assert_upgraded(path: Path, version: int) -> None:
    with Store.open(path) as store:
        assert store.schema_version() == CURRENT
        assert scalar(store, "SELECT COUNT(*) FROM schema_migrations") == CURRENT
        assert scalar(store, "PRAGMA integrity_check") == "ok"
        assert store.query_all("PRAGMA foreign_key_check") == []
        assert scalar(store, "SELECT detail FROM audit_entries WHERE id = 1") == "ACME"
        for seeded_at, sql, expected in PRESERVED:
            if version >= seeded_at:
                assert scalar(store, sql) == expected, sql
    # Reopening an upgraded database applies nothing twice.
    with Store.open(path) as store:
        assert scalar(store, "SELECT COUNT(*) FROM schema_migrations") == CURRENT


@pytest.mark.parametrize("version", [1, 5, 9, 13, 24, 41, 55, 65, 80])
def test_upgrade_from_historical_version(tmp_path: Path, version: int) -> None:
    build_old(tmp_path / f"lab-v{version}.db", version)
    assert_upgraded(tmp_path / f"lab-v{version}.db", version)


def test_upgrade_adds_current_tables(tmp_path: Path) -> None:
    path = tmp_path / "lab-old.db"
    build_old(path, 13)
    with Store.open(path) as store:
        names = {
            str(row["name"])
            for row in store.query_all("SELECT name FROM sqlite_master WHERE type = 'table'")
        }
    expected = {
        "subcontractor_audits",
        "escalation_clauses",
        "escalation_applications",
        "method_validations",
        "complaint_classifications",
    }
    assert expected <= names


def test_failed_migration_leaves_old_database_usable(tmp_path: Path) -> None:
    """A corrupt later table must not half-apply the upgrade."""
    path = tmp_path / "lab-corrupt.db"
    build_old(path, 80)
    with sqlite3.connect(path) as conn:
        conn.execute("CREATE TABLE subcontractor_audits (id INTEGER PRIMARY KEY)")
    with pytest.raises(sqlite3.OperationalError, match="subcontractor_audits"):
        Store.open(path)
    with sqlite3.connect(path) as conn:
        assert conn.execute("SELECT MAX(version) FROM schema_migrations").fetchone()[0] == 80
        assert conn.execute("SELECT code FROM method_validations").fetchone()[0] == "MV-1"
