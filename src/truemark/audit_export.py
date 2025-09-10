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
    for name, text in (("actor", actor), ("action", action), ("entity_type", entity_type)):
        if text is not None:
            if not text.strip():
                raise ValidationError(f"{name} filter must not be blank")
            cleaned[name] = text.strip()
    for name, day in (("since", since), ("until", until)):
        if day is not None:
            cleaned[name] = parse_date(name, day).isoformat()
    if "since" in cleaned and "until" in cleaned and str(cleaned["since"]) > str(cleaned["until"]):
        raise ValidationError("since must not be after until")
    for name, entry_id in (("from_id", from_id), ("to_id", to_id)):
        if entry_id is not None:
            if isinstance(entry_id, bool) or entry_id < 1:
                raise ValidationError(f"{name} must be a positive integer, got {entry_id!r}")
            cleaned[name] = entry_id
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


def _read_export(path: Path) -> dict[str, object]:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ValidationError(f"cannot read audit export {path}: {exc.strerror or exc}") from exc
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValidationError(f"audit export {path} is not valid JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise ValidationError("audit export must be a JSON object")
    if set(data) != _HEADER_FIELDS:
        raise ValidationError(
            f"audit export fields {sorted(data)} do not match {sorted(_HEADER_FIELDS)}"
        )
    if data["format"] != FORMAT:
        raise ValidationError(f"not an audit export: format {data['format']!r}")
    if data["version"] != VERSION:
        raise ValidationError(f"unsupported audit export version {data['version']!r}")
    count = data["entry_count"]
    if isinstance(count, bool) or not isinstance(count, int) or count < 0:
        raise ValidationError("entry_count must be a non-negative integer")
    if not isinstance(data["entries"], list) or not isinstance(data["filter"], dict):
        raise ValidationError("entries must be a list and filter an object")
    if not isinstance(data["batch_code"], str) or not isinstance(data["chain_head"], str):
        raise ValidationError("batch_code and chain_head must be text")
    seal = data["seal"]
    if not isinstance(seal, dict) or set(seal) != {"algorithm", "signature"}:
        raise ValidationError("seal must hold exactly algorithm and signature")
    return data


def verify_audit_export(path: Path, *, require_signature: bool = False) -> AuditVerifyResult:
    """Recompute the chain; parseable-but-tampered files report, not raise.

    Unreadable, non-JSON, wrong-format or unknown-field files raise
    ``ValidationError`` (exit 2): there is nothing meaningful to check.
    A file that parses but fails the chain, count or seal checks returns
    ``ok=False`` with the first mismatching entry id (exit 1 at the CLI).
    """
    data = _read_export(path)
    entries = data["entries"]
    if not isinstance(entries, list):  # pragma: no cover - checked in _read_export
        raise ValidationError("entries must be a list")
    declared = int(str(data["entry_count"]))
    problems: list[str] = []
    if len(entries) != declared:
        kind = "truncated" if len(entries) < declared else "extended"
        problems.append(f"entry count mismatch: declared {declared}, found {len(entries)} ({kind})")
    prev_hash = _genesis(str(data["batch_code"]))
    prev_id = 0
    first_mismatch: int | None = None
    for position, raw in enumerate(entries, start=1):
        entry_id = raw.get("id") if isinstance(raw, dict) else None
        label = entry_id if isinstance(entry_id, int) and not isinstance(entry_id, bool) else None
        problem = _entry_problem(raw, position, prev_hash, prev_id)
        if problem is not None:
            problems.append(problem)
            if first_mismatch is None:
                first_mismatch = label
        if isinstance(raw, dict) and label is not None:
            prev_id = label
            stored = raw.get("hash")
            prev_hash = stored if isinstance(stored, str) else prev_hash
    actual_first = entries[0].get("id") if entries and isinstance(entries[0], dict) else None
    actual_last = entries[-1].get("id") if entries and isinstance(entries[-1], dict) else None
    if data["first_id"] != actual_first or data["last_id"] != actual_last:
        problems.append(
            f"first/last id mismatch: declared {data['first_id']}/{data['last_id']},"
            f" found {actual_first}/{actual_last}"
        )
    if data["chain_head"] != prev_hash:
        problems.append("chain head mismatch: header does not match the entry chain")
    signature_status = _check_seal(data, problems, require_signature=require_signature)
    return AuditVerifyResult(
        ok=not problems,
        batch_code=str(data["batch_code"]),
        entries_checked=len(entries),
        declared_count=declared,
        first_mismatch_id=first_mismatch,
        signature_status=signature_status,
        chain_head=prev_hash,
        problems=tuple(problems),
    )


def _entry_problem(raw: object, position: int, prev_hash: str, prev_id: int) -> str | None:
    if not isinstance(raw, dict) or set(raw) != {*_ENTRY_FIELDS, "prev_hash", "hash"}:
        return f"entry {position}: fields do not match the audit export entry shape"
    entry_id = raw["id"]
    if isinstance(entry_id, bool) or not isinstance(entry_id, int):
        return f"entry {position}: id must be an integer"
    if isinstance(raw["entity_id"], bool) or not isinstance(raw["entity_id"], int):
        return f"entry {entry_id}: entity_id must be an integer"
    for field in ("actor", "action", "entity_type", "detail", "created_at"):
        if not isinstance(raw[field], str):
            return f"entry {entry_id}: {field} must be text"
    if entry_id <= prev_id:
        return f"entry {entry_id}: ids are not strictly increasing"
    if raw["prev_hash"] != prev_hash:
        return f"entry {entry_id}: prev_hash does not link to the previous entry"
    if raw["hash"] != _entry_hash(prev_hash, raw):
        return f"entry {entry_id}: hash mismatch (entry was altered after export)"
    return None


def _check_seal(data: dict[str, object], problems: list[str], *, require_signature: bool) -> str:
    seal = data["seal"]
    if not isinstance(seal, dict):  # pragma: no cover - checked in _read_export
        return "invalid"
    algorithm, signature = seal["algorithm"], seal["signature"]
    if algorithm == "sha256-chain":
        if signature is not None:
            problems.append("unsigned seal carries a signature")
            return "invalid"
        if require_signature:
            problems.append("export is unsigned but a signature is required")
        return "unsigned"
    if algorithm != "hmac-sha256" or not isinstance(signature, str):
        problems.append(f"unknown or malformed seal algorithm {algorithm!r}")
        return "invalid"
    key = _signing_key()
    if key is None:
        problems.append(f"export is signed but {KEY_ENV} is not set to verify it")
        return "unverifiable"
    expected = _seal(data, key)["signature"]
    if not hmac.compare_digest(str(expected), signature):
        problems.append("HMAC signature mismatch")
        return "invalid"
    return "verified"


def verify_and_record(
    store: Store, *, actor: str, path: Path, require_signature: bool = False
) -> AuditVerifyResult:
    """Verify a file and, when its batch is known here, record the outcome.

    A known batch whose recorded count/head disagree with the file fails
    verification even if the file is internally consistent: that is the
    recomputed-chain forgery the batch record exists to catch. Unknown
    batches (exported elsewhere) verify on the file alone and record
    nothing, so verification stays usable on a reviewer's machine.
    """
    result = verify_audit_export(path, require_signature=require_signature)
    row = store.query_one(
        f"SELECT {_BATCH_COLUMNS} FROM audit_export_batches WHERE code = ?",
        (result.batch_code,),
    )
    if row is None:
        return result
    batch = _batch_from_row(row)
    problems = list(result.problems)
    if batch.entry_count != result.declared_count or batch.chain_head != result.chain_head:
        problems.append("file disagrees with the recorded batch count/chain head")
    result = result._replace(ok=not problems, problems=tuple(problems))
    verified_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with store.mutation(actor) as cleaned:
        store.execute(
            "UPDATE audit_export_batches SET status = ?, verified_by = ?, verified_at = ?"
            " WHERE id = ?",
            ("verified" if result.ok else "failed", cleaned, verified_at, batch.id),
        )
        store.audit(
            actor=cleaned,
            action="audit_export.verify" if result.ok else "audit_export.verify_failed",
            entity_type="audit_export_batch",
            entity_id=batch.id,
            detail=f"{batch.code}:{'ok' if result.ok else '; '.join(problems)}",
        )
    return result
