"""Tamper-evident audit-trail export and verification.

Each exported entry carries a SHA-256 hash chained to its predecessor
(``hash = sha256(prev_hash + canonical(entry))``), and the file header
records the entry count, first/last ids and the chain head, so editing,
dropping, inserting or reordering an entry breaks verification at the
first touched entry. That is tamper-*evidence*, not authentication:
anyone holding the file can recompute a consistent chain. When the
``TRUEMARK_AUDIT_SIGNING_KEY`` environment variable is set, the header
is additionally sealed with HMAC-SHA256 under that key, which does
authenticate the export to whoever holds the key; the key is read from
the environment only and is never stored in the database or the file.
"""

import hashlib
import hmac
import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import NamedTuple

from truemark.dates import parse_date
from truemark.errors import ConflictError, NotFoundError, ValidationError
from truemark.exporting import write_text_atomic
from truemark.store import Store
from truemark.validation import require_actor, require_code

FORMAT = "truemark.audit-export"
VERSION = 1
KEY_ENV = "TRUEMARK_AUDIT_SIGNING_KEY"
_ENTRY_FIELDS = ("id", "actor", "action", "entity_type", "entity_id", "detail", "created_at")
_HEADER_FIELDS = {
    "format",
    "version",
    "batch_code",
    "exported_at",
    "exported_by",
    "filter",
    "entry_count",
    "first_id",
    "last_id",
    "chain_head",
    "seal",
    "entries",
}


class AuditExportBatch(NamedTuple):
    id: int
    code: str
    filter_json: str
    entry_count: int
    first_entry_id: int | None
    last_entry_id: int | None
    chain_head: str
    signed: bool
    status: str
    output_name: str
    created_by: str
    created_at: str
    verified_by: str
    verified_at: str | None


class AuditExportResult(NamedTuple):
    batch: AuditExportBatch
    path: str


class AuditVerifyResult(NamedTuple):
    ok: bool
    batch_code: str
    entries_checked: int
    declared_count: int
    first_mismatch_id: int | None
    signature_status: str  # verified | unsigned | unverifiable | invalid
    chain_head: str
    problems: tuple[str, ...]


def canonical(payload: object) -> str:
    """Stable JSON text: sorted keys, tight separators, no ASCII escaping."""
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _genesis(batch_code: str) -> str:
    return hashlib.sha256(f"{FORMAT}.v{VERSION}:{batch_code}".encode()).hexdigest()


def _entry_hash(prev_hash: str, entry: dict[str, object]) -> str:
    body = {field: entry[field] for field in _ENTRY_FIELDS}
    return hashlib.sha256(f"{prev_hash}\n{canonical(body)}".encode()).hexdigest()


def _signing_key() -> bytes | None:
    raw = os.environ.get(KEY_ENV, "")
    return raw.encode() if raw.strip() else None


def _seal(header: dict[str, object], key: bytes | None) -> dict[str, object]:
    if key is None:
        return {"algorithm": "sha256-chain", "signature": None}
    message = canonical({name: header[name] for name in sorted(header) if name != "seal"})
    signature = hmac.new(key, message.encode(), hashlib.sha256).hexdigest()
    return {"algorithm": "hmac-sha256", "signature": signature}


_BATCH_COLUMNS = (
    "id, code, filter_json, entry_count, first_entry_id, last_entry_id, chain_head,"
    " signed, status, output_name, created_by, created_at, verified_by, verified_at"
)


def _batch_from_row(row: sqlite3.Row) -> AuditExportBatch:
    values = {name: row[name] for name in _BATCH_COLUMNS.replace(" ", "").split(",")}
    values["signed"] = bool(values["signed"])
    return AuditExportBatch(**values)


def list_audit_batches(
    store: Store, *, status: str | None = None, limit: int = 50, offset: int = 0
) -> list[AuditExportBatch]:
    if status is not None and status not in ("exported", "verified", "failed"):
        raise ValidationError(f"status must be exported, verified or failed, got {status!r}")
    rows = store.query_all(
        f"SELECT {_BATCH_COLUMNS} FROM audit_export_batches"
        " WHERE (? IS NULL OR status = ?) ORDER BY id DESC LIMIT ? OFFSET ?",
        (status, status, max(1, min(limit, 500)), max(0, offset)),
    )
    return [_batch_from_row(row) for row in rows]


def get_audit_batch(store: Store, code: str) -> AuditExportBatch:
    row = store.query_one(
        f"SELECT {_BATCH_COLUMNS} FROM audit_export_batches WHERE code = ?",
        (require_code("code", code),),
    )
    if row is None:
        raise NotFoundError(f"audit export batch {code!r} not found")
    return _batch_from_row(row)


def _clean_filter(
    actor: str | None,
    action: str | None,
    entity_type: str | None,
    since: str | None,
    until: str | None,
    from_id: int | None,
    to_id: int | None,
) -> dict[str, object]:
    cleaned: dict[str, object] = {}
    for name, value in (("actor", actor), ("action", action), ("entity_type", entity_type)):
        if value is not None:
            if not value.strip():
                raise ValidationError(f"{name} filter must not be blank")
            cleaned[name] = value.strip()
    for name, value in (("since", since), ("until", until)):
        if value is not None:
            cleaned[name] = parse_date(name, value).isoformat()
    if "since" in cleaned and "until" in cleaned and str(cleaned["since"]) > str(cleaned["until"]):
        raise ValidationError("since must not be after until")
    for name, value in (("from_id", from_id), ("to_id", to_id)):
        if value is not None:
            if isinstance(value, bool) or value < 1:
                raise ValidationError(f"{name} must be a positive integer, got {value!r}")
            cleaned[name] = value
    if from_id is not None and to_id is not None and from_id > to_id:
        raise ValidationError("from_id must not exceed to_id")
    return cleaned


def export_audit(
    store: Store,
    *,
    actor: str,
    code: str,
    output: Path,
    force: bool = False,
    sign: bool = False,
    filter_actor: str | None = None,
    action: str | None = None,
    entity_type: str | None = None,
    since: str | None = None,
    until: str | None = None,
    from_id: int | None = None,
    to_id: int | None = None,
) -> AuditExportResult:
    """Export filtered audit entries, oldest first, as a chained JSON file.

    The batch row and its own audit entry are recorded after the snapshot
    is taken, so an export never contains the act of exporting itself.
    ``sign=True`` refuses to proceed without ``TRUEMARK_AUDIT_SIGNING_KEY``;
    a present key always seals, signed or not.
    """
    code = require_code("code", code)
    actor = require_actor(actor)
    key = _signing_key()
    if sign and key is None:
        raise ValidationError(f"--sign requires {KEY_ENV} to be set in the environment")
    if output.exists() and not force:
        raise ConflictError(f"export file already exists: {output} (pass --force)")
    existing = store.query_one("SELECT id FROM audit_export_batches WHERE code = ?", (code,))
    if existing is not None:
        raise ConflictError(f"audit export batch code already exists: {code}")
    filters = _clean_filter(filter_actor, action, entity_type, since, until, from_id, to_id)
    rows = store.query_all(
        "SELECT id, actor, action, entity_type, entity_id, detail, created_at"
        " FROM audit_entries WHERE (? IS NULL OR actor = ?)"
        " AND (? IS NULL OR action = ?) AND (? IS NULL OR entity_type = ?)"
        " AND (? IS NULL OR substr(created_at, 1, 10) >= ?)"
        " AND (? IS NULL OR substr(created_at, 1, 10) <= ?)"
        " AND (? IS NULL OR id >= ?) AND (? IS NULL OR id <= ?) ORDER BY id",
        tuple(
            filters.get(name)
            for name in ("actor", "action", "entity_type", "since", "until", "from_id", "to_id")
            for _ in (0, 1)
        ),
    )
    entries: list[dict[str, object]] = []
    prev_hash = _genesis(code)
    for row in rows:
        entry: dict[str, object] = {field: row[field] for field in _ENTRY_FIELDS}
        entry["prev_hash"] = prev_hash
        entry["hash"] = _entry_hash(prev_hash, entry)
        prev_hash = str(entry["hash"])
        entries.append(entry)
    exported_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    payload: dict[str, object] = {
        "format": FORMAT,
        "version": VERSION,
        "batch_code": code,
        "exported_at": exported_at,
        "exported_by": actor.strip(),
        "filter": filters,
        "entry_count": len(entries),
        "first_id": entries[0]["id"] if entries else None,
        "last_id": entries[-1]["id"] if entries else None,
        "chain_head": prev_hash,
        "entries": entries,
    }
    payload["seal"] = _seal(payload, key)
    write_text_atomic(output, json.dumps(payload, indent=2, ensure_ascii=False) + "\n", force=force)
    try:
        with store.mutation(actor) as cleaned_actor:
            batch_id = store.insert(
                "INSERT INTO audit_export_batches (code, filter_json, entry_count,"
                " first_entry_id, last_entry_id, chain_head, signed, output_name,"
                " created_by, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    code,
                    canonical(filters),
                    len(entries),
                    payload["first_id"],
                    payload["last_id"],
                    prev_hash,
                    1 if key else 0,
                    output.name,
                    cleaned_actor,
                    exported_at,
                ),
            )
            store.audit(
                actor=cleaned_actor,
                action="audit_export.create",
                entity_type="audit_export_batch",
                entity_id=batch_id,
                detail=f"{code}:{len(entries)} entries",
            )
    except BaseException:
        output.unlink(missing_ok=True)  # never leave a file with no batch record
        raise
    return AuditExportResult(batch=get_audit_batch(store, code), path=str(output))
