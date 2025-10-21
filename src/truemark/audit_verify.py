"""Verification of tamper-evident audit exports.

Kept apart from the exporter so a reviewer can recompute the chain
without the export path (or a database) in the way. Unreadable,
non-JSON, wrong-format or unknown-field files raise
``ValidationError`` (exit 2): there is nothing meaningful to check.
A file that parses but fails the chain, count or seal checks
reports its problems instead of raising (exit 1 at the CLI).
"""

import hmac
import json
from pathlib import Path
from typing import NamedTuple

from truemark.audit_chain import (
    ENTRY_FIELDS,
    FORMAT,
    HEADER_FIELDS,
    KEY_ENV,
    VERSION,
    entry_hash,
    genesis,
    seal,
    signing_key,
)
from truemark.errors import ValidationError


class AuditVerifyResult(NamedTuple):
    ok: bool
    batch_code: str
    entries_checked: int
    declared_count: int
    first_mismatch_id: int | None
    signature_status: str  # verified | unsigned | unverifiable | invalid
    chain_head: str
    problems: tuple[str, ...]


def read_export(path: Path) -> dict[str, object]:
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
    if set(data) != HEADER_FIELDS:
        raise ValidationError(
            f"audit export fields {sorted(data)} do not match {sorted(HEADER_FIELDS)}"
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
    seal_block = data["seal"]
    if not isinstance(seal_block, dict) or set(seal_block) != {"algorithm", "signature"}:
        raise ValidationError("seal must hold exactly algorithm and signature")
    return data


def entry_problem(raw: object, position: int, prev_hash: str, prev_id: int) -> str | None:
    if not isinstance(raw, dict) or set(raw) != {*ENTRY_FIELDS, "prev_hash", "hash"}:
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
    if raw["hash"] != entry_hash(prev_hash, raw):
        return f"entry {entry_id}: hash mismatch (entry was altered after export)"
    return None


def check_seal(data: dict[str, object], problems: list[str], *, require_signature: bool) -> str:
    seal_block = data["seal"]
    if not isinstance(seal_block, dict):  # pragma: no cover - checked in read_export
        return "invalid"
    algorithm, signature = seal_block["algorithm"], seal_block["signature"]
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
    key = signing_key()
    if key is None:
        problems.append(f"export is signed but {KEY_ENV} is not set to verify it")
        return "unverifiable"
    expected = seal(data, key)["signature"]
    if not hmac.compare_digest(str(expected), signature):
        problems.append("HMAC signature mismatch")
        return "invalid"
    return "verified"


def verify_audit_export(path: Path, *, require_signature: bool = False) -> AuditVerifyResult:
    """Recompute the chain; parseable-but-tampered files report, not raise."""
    data = read_export(path)
    entries = data["entries"]
    if not isinstance(entries, list):  # pragma: no cover - checked in read_export
        raise ValidationError("entries must be a list")
    declared = int(str(data["entry_count"]))
    problems: list[str] = []
    if len(entries) != declared:
        kind = "truncated" if len(entries) < declared else "extended"
        problems.append(f"entry count mismatch: declared {declared}, found {len(entries)} ({kind})")
    prev_hash = genesis(str(data["batch_code"]))
    prev_id = 0
    first_mismatch: int | None = None
    for position, raw in enumerate(entries, start=1):
        entry_id = raw.get("id") if isinstance(raw, dict) else None
        label = entry_id if isinstance(entry_id, int) and not isinstance(entry_id, bool) else None
        problem = entry_problem(raw, position, prev_hash, prev_id)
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
    signature_status = check_seal(data, problems, require_signature=require_signature)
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
