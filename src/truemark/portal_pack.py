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
from truemark.records import audit_change, get_record, insert_fields, list_filtered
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
    return _verification(manifest, mismatches)


def _verification(manifest: dict[str, Any], mismatches: list[str]) -> PackVerification:
    return PackVerification(
        valid=not mismatches,
        format_version=int(manifest.get("format_version") or 0),
        customer_code=str(manifest.get("customer_code") or ""),
        scope=str(manifest.get("scope") or ""),
        generated_on=str(manifest.get("generated_on") or ""),
        mismatches=",".join(mismatches),
    )


class PortalExport(NamedTuple):
    id: int
    customer_id: int
    format_version: int
    scope: str
    generated_on: str
    since_on: str | None
    generated_by: str
    pack_checksum: str
    item_count: int


EXPORT_COLUMNS = (
    "id, customer_id, format_version, scope, generated_on, since_on,"
    " generated_by, pack_checksum, item_count"
)


def export_pack(
    store: Store, *, actor: str, customer_id: int, as_of: str, scope: str = "full"
) -> dict[str, Any]:
    """Build a v2 pack and record it as the customer's latest export.

    Recording is what makes the next incremental pack possible:
    its baseline is this export's generation date. The stored
    manifest lets a presented pack be matched to the export
    that produced it.
    """
    with store.mutation(actor) as actor:
        pack = build_pack_v2(store, customer_id=customer_id, as_of=as_of, scope=scope)
        manifest = pack["manifest"]
        item_count = sum(entry["count"] for entry in manifest["sections"].values())
        export_id = insert_fields(
            store,
            "portal_exports",
            {
                "customer_id": customer_id,
                "format_version": FORMAT_VERSION,
                "scope": manifest["scope"],
                "generated_on": manifest["generated_on"],
                "since_on": manifest["since_on"],
                "generated_by": actor,
                "manifest_json": _canonical(manifest),
                "pack_checksum": manifest["pack_checksum"],
                "item_count": item_count,
            },
        )
        detail = f"{manifest['customer_code']}:{manifest['scope']}:{item_count} items"
        audit_change(store, actor, "portal.export", "portal_export", export_id, detail)
    return {**pack, "export_id": export_id}


def get_export(store: Store, export_id: int) -> PortalExport:
    return get_record(
        store, PortalExport, "portal_exports", EXPORT_COLUMNS, export_id, "portal export"
    )


def list_exports(
    store: Store,
    *,
    customer_id: int | None = None,
    scope: str | None = None,
    limit: int | None = None,
    offset: int = 0,
) -> list[PortalExport]:
    if scope is not None:
        require_choice("scope", scope, SCOPES)
    return list_filtered(
        store,
        PortalExport,
        "portal_exports",
        EXPORT_COLUMNS,
        [("customer_id", customer_id), ("scope", scope)],
        "generated_on DESC, id DESC",
        page=(limit, offset),
    )


def verify_export(store: Store, export_id: int) -> PackVerification:
    """Check a stored export manifest still seals to its checksum."""
    row = store.query_one(
        "SELECT manifest_json, pack_checksum FROM portal_exports WHERE id = ?", (export_id,)
    )
    if row is None:
        get_export(store, export_id)  # raises NotFoundError with the label
        raise ValidationError(f"portal export not found: {export_id}")
    manifest = json.loads(str(row["manifest_json"]))
    sealed = {key: value for key, value in manifest.items() if key != "pack_checksum"}
    mismatches: list[str] = []
    if manifest.get("pack_checksum") != _checksum(sealed):
        mismatches.append("manifest:checksum")
    if manifest.get("pack_checksum") != row["pack_checksum"]:
        mismatches.append("manifest:stored_checksum")
    return _verification(manifest, mismatches)
