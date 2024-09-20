"""Append-only schema migrations.

Migrations are never edited after release; a schema change is a new entry.
Versions must be contiguous starting at 1 — the store checks this before
applying anything, and each migration applies inside one transaction.
"""

MIGRATIONS: tuple[tuple[int, str, str], ...] = (
    (
        1,
        "audit trail",
        """
        CREATE TABLE audit_entries (
            id INTEGER PRIMARY KEY,
            actor TEXT NOT NULL CHECK (length(trim(actor)) > 0),
            action TEXT NOT NULL,
            entity_type TEXT NOT NULL,
            entity_id INTEGER NOT NULL,
            detail TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE INDEX audit_entity_idx ON audit_entries (entity_type, entity_id);
        """,
    ),
    (
        2,
        "customers",
        """
        CREATE TABLE customers (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            email TEXT NOT NULL DEFAULT '',
            active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1))
        );
        """,
    ),
    (
        3,
        "technicians",
        """
CREATE TABLE technicians (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            email TEXT NOT NULL DEFAULT '',
            competency_level INTEGER NOT NULL CHECK (competency_level BETWEEN 1 AND 5),
            active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1))
        );
        """,
    ),
    (
        4,
        "reference standards",
        """
CREATE TABLE reference_standards (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            serial TEXT NOT NULL,
            traceability_ref TEXT NOT NULL,
            calibrated_on TEXT NOT NULL,
            expires_on TEXT NOT NULL,
            uncertainty TEXT NOT NULL,
            unit TEXT NOT NULL,
            active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
            CHECK (expires_on > calibrated_on)
        );
        """,
    ),
)


def check_contiguous(migrations: tuple[tuple[int, str, str], ...]) -> None:
    versions = [version for version, _name, _sql in migrations]
    expected = list(range(1, len(migrations) + 1))
    if versions != expected:
        raise ValueError(f"migration versions must be contiguous from 1, got {versions}")
