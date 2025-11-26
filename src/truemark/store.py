"""SQLite persistence: connection, transactions, migrations, audit writes.

Rules enforced here so domain code cannot bypass them:
- values are always bound parameters, never interpolated into SQL text;
- multi-row writes run inside ``BEGIN IMMEDIATE`` and nested calls join the
  outer transaction instead of committing early;
- the database file is created (and kept) with ``0600`` permissions;
- every audit entry carries a required, non-blank actor.
"""

import importlib
import os
import sqlite3
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from truemark.errors import ConflictError, DatabaseError
from truemark.schema import MIGRATIONS, check_contiguous
from truemark.specs import AuditEntry
from truemark.validation import page_clause, require_actor

UTC = timezone.utc

# The actor-registry rule lives in the actors domain module, which
# builds on this store; importing it here at module load would be
# circular. Instead the actors module registers its check as a
# callback (see register_actor_check) and mutation() invokes it.
ActorCheck = Callable[["Store", str], None]
_actor_check: ActorCheck | None = None


def register_actor_check(check: ActorCheck | None) -> ActorCheck | None:
    """Install the mutation actor check; returns the previous one."""
    global _actor_check
    previous = _actor_check
    _actor_check = check
    return previous


def actor_check_registered() -> bool:
    return _actor_check is not None


def migration_statements(sql: str) -> list[str]:
    """Split migration SQL into complete statements.

    Uses sqlite3's own completeness check, so a semicolon inside a
    string literal does not split a statement in half.
    """
    statements: list[str] = []
    buffer = ""
    for line in sql.splitlines(keepends=True):
        buffer += line
        if sqlite3.complete_statement(buffer):
            if buffer.strip().strip(";").strip():
                statements.append(buffer)
            buffer = ""
    if buffer.strip():
        statements.append(buffer)
    return statements


class Store:
    def __init__(self, connection: sqlite3.Connection, path: Path | None) -> None:
        self._conn = connection
        self.path = path
        self._depth = 0
        self._savepoint_seq = 0

    @classmethod
    def open(cls, path: str | Path, *, create: bool = False) -> "Store":
        text = str(path)
        if text == ":memory:":
            conn = sqlite3.connect(":memory:", isolation_level=None)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys = ON")
            store = cls(conn, None)
            store.migrate()
            return store
        file_path = Path(path)
        if not file_path.exists():
            if not create:
                raise DatabaseError(
                    f"database does not exist: {file_path} (run 'truemark init' first)"
                )
            file_path.parent.mkdir(parents=True, exist_ok=True)
            fd = os.open(file_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            os.close(fd)
        else:
            # Tighten a pre-existing file rather than trusting its mode.
            os.chmod(file_path, 0o600)
        try:
            conn = sqlite3.connect(str(file_path), isolation_level=None)
        except sqlite3.Error as exc:
            raise DatabaseError(f"cannot open database {file_path}: {exc}") from exc
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA journal_mode = WAL")
        store = cls(conn, file_path)
        store.migrate()
        return store

    def close(self) -> None:
        self._conn.close()

    def backup_into(self, destination: sqlite3.Connection) -> None:
        """Consistent online backup into another SQLite connection."""
        self._conn.backup(destination)

    def __enter__(self) -> "Store":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    # -- migrations -----------------------------------------------------
    def migrate(self) -> int:
        check_contiguous(MIGRATIONS)
        self._conn.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations "
            "(version INTEGER PRIMARY KEY, name TEXT NOT NULL, applied_at TEXT NOT NULL)"
        )
        applied = {
            int(row[0]) for row in self._conn.execute("SELECT version FROM schema_migrations")
        }
        for version, name, sql in MIGRATIONS:
            if version in applied:
                continue
            with self.transaction():
                # executescript would implicitly commit and break atomicity,
                # so migration statements run one by one in the transaction.
                for statement in migration_statements(sql):
                    self._conn.execute(statement)
                self._conn.execute(
                    "INSERT INTO schema_migrations (version, name, applied_at) VALUES (?, ?, ?)",
                    (version, name, _now()),
                )
        return len(MIGRATIONS)

    def schema_version(self) -> int:
        row = self._conn.execute("SELECT COALESCE(MAX(version), 0) FROM schema_migrations")
        return int(row.fetchone()[0])

    # -- transactions ---------------------------------------------------
    @contextmanager
    def transaction(self) -> Iterator[None]:
        if self._depth > 0:
            self._depth += 1
            try:
                yield
            finally:
                self._depth -= 1
            return
        self._conn.execute("BEGIN IMMEDIATE")
        self._depth = 1
        try:
            yield
        except BaseException:
            self._conn.execute("ROLLBACK")
            raise
        else:
            self._conn.execute("COMMIT")
        finally:
            self._depth = 0

    @contextmanager
    def mutation(self, actor: str) -> Iterator[str]:
        """A write transaction by a named actor.

        Validates the actor before opening the transaction and yields
        the cleaned name, so mutating operations state their actor and
        atomicity in one line instead of repeating both everywhere.
        Once the actor registry is in use, unregistered or inactive
        actors are refused here, at the one choke point every
        mutation passes through.
        """
        cleaned = require_actor(actor)
        self._run_actor_check(cleaned)
        with self.transaction():
            yield cleaned

    def _run_actor_check(self, code: str) -> None:
        """Invoke the registered actor-registry check, if any.

        The registry query itself lives in the actors module; this
        layer only knows the callback protocol. If no callback has
        registered yet (a direct domain caller who never imported
        the actors module), load that module by name once so its
        registration happens and enforcement cannot be skipped by
        import order. An empty registry remains the legacy
        single-operator mode, decided by the callback itself.
        """
        if _actor_check is None:
            # Importing registers the callback; if the module was
            # already loaded and the callback since cleared, fetch
            # its check by name and register that.
            module = importlib.import_module("truemark.actors")
            if _actor_check is None:
                register_actor_check(module.check_mutation_actor)
        if _actor_check is not None:
            _actor_check(self, code)

    @contextmanager
    def savepoint(self) -> Iterator[None]:
        """Roll back only this unit of work, keeping the outer transaction.

        Imports use one savepoint per row inside a single transaction: a
        refused row leaves no trace (including its audit entry) while rows
        already accepted stay accepted. The savepoint name is generated
        from a counter, never from caller input.
        """
        if self._depth == 0:
            raise DatabaseError("savepoint requires an enclosing transaction")
        self._savepoint_seq += 1
        name = f"truemark_sp_{self._savepoint_seq}"
        self._conn.execute(f"SAVEPOINT {name}")
        try:
            yield
        except BaseException:
            self._conn.execute(f"ROLLBACK TO {name}")
            self._conn.execute(f"RELEASE {name}")
            raise
        else:
            self._conn.execute(f"RELEASE {name}")

    # -- query helpers (bound parameters only) --------------------------
    def execute(self, sql: str, params: Sequence[Any] = ()) -> sqlite3.Cursor:
        try:
            return self._conn.execute(sql, tuple(params))
        except sqlite3.IntegrityError as exc:
            raise ConflictError(f"database integrity conflict: {exc}") from exc
        except sqlite3.Error as exc:
            raise DatabaseError(f"database operation failed: {exc}") from exc

    def query_one(self, sql: str, params: Sequence[Any] = ()) -> sqlite3.Row | None:
        row: sqlite3.Row | None = self.execute(sql, params).fetchone()
        return row

    def query_all(self, sql: str, params: Sequence[Any] = ()) -> list[sqlite3.Row]:
        return list(self.execute(sql, params).fetchall())

    def insert(self, sql: str, params: Sequence[Any] = ()) -> int:
        cursor = self.execute(sql, params)
        if cursor.lastrowid is None:  # pragma: no cover - sqlite always sets it
            raise DatabaseError("insert did not return a row id")
        return int(cursor.lastrowid)

    # -- audit ----------------------------------------------------------
    def audit(
        self, *, actor: str, action: str, entity_type: str, entity_id: int, detail: str = ""
    ) -> None:
        cleaned = require_actor(actor)
        self.execute(
            "INSERT INTO audit_entries (actor, action, entity_type, entity_id, detail, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (cleaned, action, entity_type, entity_id, detail, _now()),
        )

    def list_audit(
        self,
        *,
        entity_type: str | None = None,
        entity_id: int | None = None,
        actor: str | None = None,
        action: str | None = None,
        since: str | None = None,
        until: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[AuditEntry]:
        """Audit entries, newest first, filtered and paged.

        ``since``/``until`` are inclusive ISO dates compared against
        the entry timestamp's day.
        """
        clause, page_params = page_clause(limit, offset)
        rows = self.query_all(
            f"""
            SELECT id, actor, action, entity_type, entity_id, detail, created_at
            FROM audit_entries
            WHERE (? IS NULL OR entity_type = ?)
              AND (? IS NULL OR entity_id = ?)
              AND (? IS NULL OR actor = ?)
              AND (? IS NULL OR action = ?)
              AND (? IS NULL OR substr(created_at, 1, 10) >= ?)
              AND (? IS NULL OR substr(created_at, 1, 10) <= ?)
            ORDER BY id DESC{clause}
            """,
            (
                entity_type,
                entity_type,
                entity_id,
                entity_id,
                actor,
                actor,
                action,
                action,
                since,
                since,
                until,
                until,
                *page_params,
            ),
        )
        return [
            AuditEntry(
                id=int(row["id"]),
                actor=str(row["actor"]),
                action=str(row["action"]),
                entity_type=str(row["entity_type"]),
                entity_id=int(row["entity_id"]),
                detail=str(row["detail"]),
                created_at=str(row["created_at"]),
            )
            for row in rows
        ]


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")
