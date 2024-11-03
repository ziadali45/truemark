"""Consistent SQLite backup, verification and restore.

A backup is a real SQLite database produced with the online backup API
(never a file copy of a live WAL database), written ``0600`` and never
silently overwriting an existing file. Restore verifies integrity,
foreign keys and schema version before it touches the target, and the
replacement itself is an atomic rename in the target directory.
"""

import os
import sqlite3
import tempfile
from pathlib import Path
from typing import NamedTuple

from truemark.errors import ConflictError, DatabaseError, ValidationError
from truemark.schema import MIGRATIONS
from truemark.store import Store
from truemark.validation import require_actor

# Table -> first schema version that contains it. A backup from an older
# schema is restorable (it migrates forward on open), so only the tables
# its own version should have are required.
REQUIRED_TABLES: dict[str, int] = {
    "schema_migrations": 1,
    "audit_entries": 1,
    "customers": 2,
    "technicians": 3,
    "reference_standards": 4,
    "instruments": 5,
    "calibration_jobs": 6,
    "measurement_points": 7,
    "nonconformances": 8,
    "certificates": 9,
    "invoices": 10,
    "invoice_lines": 10,
    "procedures": 12,
    "procedure_points": 12,
}


class BackupInfo(NamedTuple):
    path: str
    schema_version: int
    integrity: str
    customers: int
    jobs: int
    certificates: int


def _temp_path(directory: Path) -> Path:
    fd, name = tempfile.mkstemp(prefix=".truemark-backup-", dir=directory)
    os.close(fd)
    os.chmod(name, 0o600)
    return Path(name)


def _place_no_overwrite(temp: Path, destination: Path) -> None:
    try:
        os.link(temp, destination)
    except FileExistsError:
        raise
    except OSError:
        # Filesystem without hard links: exclusive-create copy instead,
        # which still refuses to overwrite an existing destination.
        fd = os.open(destination, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        try:
            with os.fdopen(fd, "wb") as out, temp.open("rb") as source:
                while chunk := source.read(1024 * 1024):
                    out.write(chunk)
        except BaseException:
            destination.unlink(missing_ok=True)
            raise
    temp.unlink()


def _place(temp: Path, destination: Path, *, force: bool) -> None:
    try:
        if force:
            os.replace(temp, destination)
        else:
            _place_no_overwrite(temp, destination)
    except FileExistsError:
        temp.unlink(missing_ok=True)
        raise ConflictError(
            f"file already exists: {destination} (pass --force to overwrite)"
        ) from None
    os.chmod(destination, 0o600)


def create_backup(
    store: Store, *, actor: str, destination: Path, force: bool = False
) -> BackupInfo:
    actor = require_actor(actor)
    if store.path is not None and destination.resolve() == store.path.resolve():
        raise ValidationError("backup destination must differ from the live database")
    if destination.exists() and not force:
        raise ConflictError(f"backup file already exists: {destination} (pass --force)")
    if not destination.parent.exists():
        raise ValidationError(f"backup directory does not exist: {destination.parent}")
    with store.transaction():
        store.audit(
            actor=actor,
            action="database.backup",
            entity_type="database",
            entity_id=0,
            detail=destination.name,
        )
    temp = _temp_path(destination.parent)
    try:
        target = sqlite3.connect(str(temp))
        try:
            store.backup_into(target)
        finally:
            target.close()
        info = verify_backup(temp)
        _place(temp, destination, force=force)
    except BaseException:
        temp.unlink(missing_ok=True)
        raise
    return BackupInfo(
        path=str(destination),
        schema_version=info.schema_version,
        integrity=info.integrity,
        customers=info.customers,
        jobs=info.jobs,
        certificates=info.certificates,
    )


def verify_backup(path: Path) -> BackupInfo:
    if not path.is_file():
        raise ValidationError(f"backup file does not exist: {path}")
    try:
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    except sqlite3.Error as exc:
        raise DatabaseError(f"cannot open backup {path}: {exc}") from exc
    try:
        integrity_row = conn.execute("PRAGMA integrity_check").fetchone()
        integrity = str(integrity_row[0]) if integrity_row else "unknown"
        if integrity != "ok":
            raise DatabaseError(f"backup {path} failed integrity check: {integrity}")
        violations = conn.execute("PRAGMA foreign_key_check").fetchall()
        if violations:
            raise DatabaseError(f"backup {path} has {len(violations)} foreign-key violation(s)")
        tables = {
            str(row[0])
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        }
        if "schema_migrations" not in tables:
            raise DatabaseError(f"backup {path} is not a Truemark database")
        version_row = conn.execute(
            "SELECT COALESCE(MAX(version), 0) FROM schema_migrations"
        ).fetchone()
        version = int(version_row[0])
        if version < 1 or version > len(MIGRATIONS):
            raise DatabaseError(
                f"backup {path} has schema version {version}; this build supports "
                f"1..{len(MIGRATIONS)}"
            )
        missing = [
            name
            for name, since in REQUIRED_TABLES.items()
            if since <= version and name not in tables
        ]
        if missing:
            raise DatabaseError(
                f"backup {path} is not a Truemark database; missing table(s): {', '.join(missing)}"
            )
        counts = {
            name: (
                int(conn.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0])
                if name in tables
                else 0
            )
            for name in ("customers", "calibration_jobs", "certificates")
        }
    except sqlite3.Error as exc:
        raise DatabaseError(f"backup {path} is not a readable database: {exc}") from exc
    finally:
        conn.close()
    return BackupInfo(
        path=str(path),
        schema_version=version,
        integrity=integrity,
        customers=counts["customers"],
        jobs=counts["calibration_jobs"],
        certificates=counts["certificates"],
    )


def restore_backup(
    backup_path: Path, target_path: Path, *, actor: str, force: bool = False
) -> BackupInfo:
    """Replace ``target_path`` with a verified backup, atomically.

    The backup is verified before anything is touched, copied through the
    SQLite backup API into a temporary file beside the target, verified
    again, and renamed over the target. Stale WAL sidecars from the old
    database are removed so they cannot be replayed into the restored
    file. The restored database is then opened (migrating it forward if
    it predates this build) and the restore itself is audited.
    """
    actor = require_actor(actor)
    if backup_path.resolve() == target_path.resolve():
        raise ValidationError("backup and target must be different files")
    info = verify_backup(backup_path)
    if target_path.exists() and not force:
        raise ConflictError(
            f"target database already exists: {target_path} (pass --force to replace it)"
        )
    if not target_path.parent.exists():
        raise ValidationError(f"target directory does not exist: {target_path.parent}")
    temp = _temp_path(target_path.parent)
    try:
        source = sqlite3.connect(f"file:{backup_path}?mode=ro", uri=True)
        try:
            destination = sqlite3.connect(str(temp))
            try:
                source.backup(destination)
            finally:
                destination.close()
        finally:
            source.close()
        verify_backup(temp)
        _place(temp, target_path, force=True)
    except BaseException:
        temp.unlink(missing_ok=True)
        raise
    for suffix in ("-wal", "-shm"):
        Path(f"{target_path}{suffix}").unlink(missing_ok=True)
    with Store.open(target_path) as store, store.transaction():
        store.audit(
            actor=actor,
            action="database.restore",
            entity_type="database",
            entity_id=0,
            detail=backup_path.name,
        )
        version = store.schema_version()
    return BackupInfo(
        path=str(target_path),
        schema_version=version,
        integrity=info.integrity,
        customers=info.customers,
        jobs=info.jobs,
        certificates=info.certificates,
    )
