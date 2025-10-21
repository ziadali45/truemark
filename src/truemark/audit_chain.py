"""Hash-chain primitives shared by audit export and verification.

The chain is tamper-*evidence*, not authentication: anyone holding
an export can recompute a consistent chain. When the
``TRUEMARK_AUDIT_SIGNING_KEY`` environment variable is set, the
header is additionally sealed with HMAC-SHA256 under that key,
which does authenticate the export to whoever holds the key; the
key is read from the environment only and is never stored in the
database or the file. Keeping these primitives in one module means
the exporter and the verifier can never drift apart on what a
valid chain is.
"""

import hashlib
import hmac
import json
import os

FORMAT = "truemark.audit-export"
VERSION = 1
KEY_ENV = "TRUEMARK_AUDIT_SIGNING_KEY"
ENTRY_FIELDS = ("id", "actor", "action", "entity_type", "entity_id", "detail", "created_at")
HEADER_FIELDS = {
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


def canonical(payload: object) -> str:
    """Stable JSON text: sorted keys, tight separators, no ASCII escaping."""
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def genesis(batch_code: str) -> str:
    """Chain seed for one batch, so chains never share a starting point."""
    return hashlib.sha256(f"{FORMAT}.v{VERSION}:{batch_code}".encode()).hexdigest()


def entry_hash(prev_hash: str, entry: dict[str, object]) -> str:
    body = {field: entry[field] for field in ENTRY_FIELDS}
    return hashlib.sha256(f"{prev_hash}\n{canonical(body)}".encode()).hexdigest()


def signing_key() -> bytes | None:
    raw = os.environ.get(KEY_ENV, "")
    return raw.encode() if raw.strip() else None


def seal(header: dict[str, object], key: bytes | None) -> dict[str, object]:
    if key is None:
        return {"algorithm": "sha256-chain", "signature": None}
    message = canonical({name: header[name] for name in sorted(header) if name != "seal"})
    signature = hmac.new(key, message.encode(), hashlib.sha256).hexdigest()
    return {"algorithm": "hmac-sha256", "signature": signature}
