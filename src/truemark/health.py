"""Database health checks for operators and container healthchecks.

Reports what can actually be verified locally: SQLite integrity,
foreign-key violations, schema version against the code's migrations,
and the database file's size and permissions. Anything unhealthy is
listed in ``problems`` and makes ``ok`` false; the CLI exits 1 then,
so a scheduler or container healthcheck can rely on the exit code.
"""

import os
import stat
from typing import NamedTuple

from truemark.schema import MIGRATIONS
from truemark.store import Store


class HealthReport(NamedTuple):
    database: str
    schema_version: int
    expected_schema_version: int
    integrity: str
    foreign_key_violations: int
    size_bytes: int
    permissions: str
    ok: bool
    problems: tuple[str, ...]
    page_count: int = 0
    freelist_pages: int = 0
    journal_mode: str = ""
    table_count: int = 0
    audit_entries: int = 0
    encoding: str = ""


_PRAGMA_QUERIES = {
    "page_count": "PRAGMA page_count",
    "freelist_count": "PRAGMA freelist_count",
    "journal_mode": "PRAGMA journal_mode",
    "encoding": "PRAGMA encoding",
}


def _pragma_int(store: Store, name: str) -> int:
    row = store.query_one(_PRAGMA_QUERIES[name])
    return int(row[0]) if row else 0


def _pragma_text(store: Store, name: str) -> str:
    row = store.query_one(_PRAGMA_QUERIES[name])
    return str(row[0]) if row else ""


def check_health(store: Store) -> HealthReport:
    integrity_row = store.query_one("PRAGMA integrity_check")
    integrity = str(integrity_row[0]) if integrity_row else "unknown"
    fk_rows = store.query_all("PRAGMA foreign_key_check")
    version = store.schema_version()
    expected = len(MIGRATIONS)
    problems: list[str] = []
    if integrity != "ok":
        problems.append(f"integrity_check: {integrity}")
    if fk_rows:
        problems.append(f"{len(fk_rows)} foreign key violation(s)")
    if version != expected:
        problems.append(f"schema version {version}, expected {expected}")
    page_count = _pragma_int(store, "page_count")
    freelist_pages = _pragma_int(store, "freelist_count")
    if page_count and freelist_pages * 2 > page_count:
        problems.append(f"database is {freelist_pages} of {page_count} pages free; consider VACUUM")
    table_row = store.query_one(
        "SELECT COUNT(*) FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
    )
    audit_row = store.query_one("SELECT COUNT(*) FROM audit_entries")
    size_bytes = 0
    permissions = ""
    if store.path is not None and store.path.exists():
        info = store.path.stat()
        size_bytes = info.st_size
        permissions = oct(stat.S_IMODE(info.st_mode))
        if os.name == "posix" and stat.S_IMODE(info.st_mode) & 0o077:
            problems.append(f"database permissions {permissions} are wider than 0600")
    return HealthReport(
        database=str(store.path),
        schema_version=version,
        expected_schema_version=expected,
        integrity=integrity,
        foreign_key_violations=len(fk_rows),
        size_bytes=size_bytes,
        permissions=permissions,
        ok=not problems,
        problems=tuple(problems),
        page_count=page_count,
        freelist_pages=freelist_pages,
        journal_mode=_pragma_text(store, "journal_mode"),
        table_count=int(table_row[0]) if table_row else 0,
        audit_entries=int(audit_row[0]) if audit_row else 0,
        encoding=_pragma_text(store, "encoding"),
    )
