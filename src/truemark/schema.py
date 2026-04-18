"""Append-only schema migrations: the registry.

Migrations are never edited after release; a schema change is a new
entry appended to schema_extensions. Versions must be contiguous
starting at 1 — the store checks this before applying anything, and
each migration applies inside one transaction. The tuples live in
version-ordered modules (foundation 1-13, operations 14-23,
extensions 24+) and are concatenated here in order.
"""

from truemark.schema_assurance import ASSURANCE_MIGRATIONS
from truemark.schema_commercial import COMMERCIAL_MIGRATIONS
from truemark.schema_extensions import EXTENSIONS_MIGRATIONS
from truemark.schema_foundation import FOUNDATION_MIGRATIONS
from truemark.schema_latest import LATEST_MIGRATIONS
from truemark.schema_operations import OPERATIONS_MIGRATIONS
from truemark.schema_partners import PARTNER_MIGRATIONS
from truemark.schema_quality import QUALITY_MIGRATIONS
from truemark.schema_round6 import ROUND6_MIGRATIONS
from truemark.schema_round7 import ROUND7_MIGRATIONS
from truemark.schema_round7_late import ROUND7_LATE_MIGRATIONS
from truemark.schema_round8 import ROUND8_MIGRATIONS
from truemark.schema_round9 import ROUND9_MIGRATIONS
from truemark.schema_round10 import ROUND10_MIGRATIONS

MIGRATIONS: tuple[tuple[int, str, str], ...] = (
    *FOUNDATION_MIGRATIONS,
    *OPERATIONS_MIGRATIONS,
    *EXTENSIONS_MIGRATIONS,
    *QUALITY_MIGRATIONS,
    *COMMERCIAL_MIGRATIONS,
    *ASSURANCE_MIGRATIONS,
    *PARTNER_MIGRATIONS,
    *LATEST_MIGRATIONS,
    *ROUND6_MIGRATIONS,
    *ROUND7_MIGRATIONS,
    *ROUND7_LATE_MIGRATIONS,
    *ROUND8_MIGRATIONS,
    *ROUND9_MIGRATIONS,
    *ROUND10_MIGRATIONS,
)


def check_contiguous(migrations: tuple[tuple[int, str, str], ...]) -> None:
    versions = [version for version, _name, _sql in migrations]
    expected = list(range(1, len(migrations) + 1))
    if versions != expected:
        raise ValueError(f"migration versions must be contiguous from 1, got {versions}")
