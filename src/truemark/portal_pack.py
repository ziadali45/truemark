"""Customer portal export packs, format version 2.

A v2 pack wraps the customer summary sections in a manifest:
format version, generation date, scope, the incremental
baseline when there is one, and a SHA-256 checksum plus item
count per section, sealed by a pack checksum over the
manifest itself. Anyone holding the pack can verify it was
not altered section by section. Incremental packs carry only
what changed since the customer's previous export (jobs,
certificates and invoices dated after the baseline, plus
instruments needing attention); full packs carry everything
the v1 summary carried.
"""

import hashlib
import json
from typing import Any, NamedTuple

from truemark.customers import get_customer
from truemark.dates import parse_date
from truemark.errors import ValidationError
from truemark.portal import build_customer_pack
from truemark.store import Store
from truemark.validation import require_choice

FORMAT_VERSION = 2
SCOPES = ("full", "incremental")
SECTIONS = ("instruments", "recent_jobs", "current_certificates", "invoices")
EPOCH = "1970-01-01"


class PackVerification(NamedTuple):
    valid: bool
    format_version: int
    customer_code: str
    scope: str
    generated_on: str
    mismatches: str


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)


def _checksum(value: Any) -> str:
    return hashlib.sha256(_canonical(value).encode("utf-8")).hexdigest()


def _after(value: Any, since: str) -> bool:
    return value is not None and str(value) > since


def _incremental_sections(pack: dict[str, Any], since: str) -> dict[str, Any]:
    return {
        "instruments": [item for item in pack["instruments"] if item["due_state"] != "current"],
        "recent_jobs": [
            job
            for job in pack["recent_jobs"]
            if _after(job["received_on"], since) or _after(job["completed_on"], since)
        ],
        "current_certificates": [
            cert for cert in pack["current_certificates"] if _after(cert["issued_on"], since)
        ],
        "invoices": [
            invoice for invoice in pack["invoices"] if _after(invoice["issued_on"], since)
        ],
    }


def last_export_on(store: Store, customer_id: int) -> str | None:
    row = store.query_one(
        "SELECT MAX(generated_on) AS latest FROM portal_exports WHERE customer_id = ?",
        (customer_id,),
    )
    return str(row["latest"]) if row is not None and row["latest"] is not None else None


def build_pack_v2(
    store: Store, *, customer_id: int, as_of: str, scope: str = "full"
) -> dict[str, Any]:
    """Build a v2 pack without recording it as an export."""
    scope = require_choice("scope", scope, SCOPES)
    day = parse_date("as_of", as_of)
    customer = get_customer(store, customer_id)
    base = build_customer_pack(store, customer_id=customer_id, as_of=day.isoformat())
    since = None
    if scope == "incremental":
        since = last_export_on(store, customer_id) or EPOCH
        sections = _incremental_sections(base, since)
    else:
        sections = {name: base[name] for name in SECTIONS}
    manifest: dict[str, Any] = {
        "format_version": FORMAT_VERSION,
        "generated_on": day.isoformat(),
        "customer_id": customer.id,
        "customer_code": customer.code,
        "scope": scope,
        "since_on": since,
        "sections": {
            name: {"count": len(sections[name]), "sha256": _checksum(sections[name])}
            for name in SECTIONS
        },
    }
    manifest["pack_checksum"] = _checksum(manifest)
    return {
        "manifest": manifest,
        "customer": base["customer"],
        "as_of": base["as_of"],
        "summary": base["summary"],
        "sections": sections,
    }


def verify_pack(pack: dict[str, Any]) -> PackVerification:
    """Recompute every checksum in a pack and report mismatches."""
    manifest = pack.get("manifest")
    if not isinstance(manifest, dict):
        raise ValidationError("pack has no manifest object")
    sections = pack.get("sections")
    if not isinstance(sections, dict):
        raise ValidationError("pack has no sections object")
    mismatches: list[str] = []
    declared = manifest.get("sections")
    if not isinstance(declared, dict):
        raise ValidationError("manifest has no sections object")
    for name in SECTIONS:
        entry = declared.get(name)
        items = sections.get(name)
        if not isinstance(entry, dict) or not isinstance(items, list):
            mismatches.append(f"{name}:missing")
            continue
        if entry.get("count") != len(items):
            mismatches.append(f"{name}:count")
        if entry.get("sha256") != _checksum(items):
            mismatches.append(f"{name}:checksum")
    sealed = {key: value for key, value in manifest.items() if key != "pack_checksum"}
    if manifest.get("pack_checksum") != _checksum(sealed):
        mismatches.append("manifest:checksum")
    if manifest.get("format_version") != FORMAT_VERSION:
        mismatches.append("manifest:format_version")
    return PackVerification(
        valid=not mismatches,
        format_version=int(manifest.get("format_version") or 0),
        customer_code=str(manifest.get("customer_code") or ""),
        scope=str(manifest.get("scope") or ""),
        generated_on=str(manifest.get("generated_on") or ""),
        mismatches=",".join(mismatches),
    )
