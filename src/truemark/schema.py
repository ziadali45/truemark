"""Append-only schema migrations: the registry.

Migrations are never edited after release; a schema change is a new
entry appended to schema_extensions. Versions must be contiguous
starting at 1 — the store checks this before applying anything, and
each migration applies inside one transaction. The tuples live in
version-ordered modules (foundation 1-13, operations 14-23,
extensions 24+) and are concatenated here in order.
"""

from truemark.schema_extensions import EXTENSIONS_MIGRATIONS
from truemark.schema_foundation import FOUNDATION_MIGRATIONS
from truemark.schema_operations import OPERATIONS_MIGRATIONS

MIGRATIONS: tuple[tuple[int, str, str], ...] = (
    *FOUNDATION_MIGRATIONS,
    *OPERATIONS_MIGRATIONS,
    *EXTENSIONS_MIGRATIONS,
    (
        28,
        "customer credit terms",
        """
        ALTER TABLE customers ADD COLUMN credit_limit_cents INTEGER
            CHECK (credit_limit_cents IS NULL OR credit_limit_cents >= 0);
        ALTER TABLE customers ADD COLUMN payment_terms_days INTEGER NOT NULL
            DEFAULT 30 CHECK (payment_terms_days BETWEEN 0 AND 365);
        ALTER TABLE invoices ADD COLUMN due_on TEXT;
        """,
    ),
    (
        29,
        "capacity planning",
        """
        ALTER TABLE procedures ADD COLUMN estimated_minutes INTEGER NOT NULL
            DEFAULT 60 CHECK (estimated_minutes BETWEEN 1 AND 10080);
        ALTER TABLE technicians ADD COLUMN weekly_capacity_minutes INTEGER NOT NULL
            DEFAULT 2400 CHECK (weekly_capacity_minutes BETWEEN 0 AND 10080);
        """,
    ),
    (
        30,
        "invoice tax snapshot",
        """
        ALTER TABLE invoices ADD COLUMN tax_rate_pct TEXT NOT NULL DEFAULT '0';
        ALTER TABLE invoices ADD COLUMN tax_cents INTEGER NOT NULL DEFAULT 0
            CHECK (tax_cents >= 0);
        """,
    ),
    (
        31,
        "invoice payment reminders",
        """
        CREATE TABLE invoice_reminders (
            id INTEGER PRIMARY KEY,
            invoice_id INTEGER NOT NULL REFERENCES invoices(id),
            level INTEGER NOT NULL CHECK (level BETWEEN 1 AND 3),
            sent_on TEXT NOT NULL,
            sent_by TEXT NOT NULL,
            channel TEXT NOT NULL DEFAULT 'email'
                CHECK (channel IN ('email', 'phone', 'letter', 'other')),
            note TEXT NOT NULL DEFAULT '',
            UNIQUE (invoice_id, level)
        );
        CREATE INDEX invoice_reminders_invoice_idx ON invoice_reminders(invoice_id);
        """,
    ),
)


def check_contiguous(migrations: tuple[tuple[int, str, str], ...]) -> None:
    versions = [version for version, _name, _sql in migrations]
    expected = list(range(1, len(migrations) + 1))
    if versions != expected:
        raise ValueError(f"migration versions must be contiguous from 1, got {versions}")
