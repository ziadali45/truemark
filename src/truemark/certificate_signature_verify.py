"""Verification of certificate signatures and amendment chains.

Verification recomputes the payload from the live record, so any
post-signing edit to the certificate or its frozen budget snapshot
shows up as a payload-hash mismatch. A seal made under a different
key is ``unverifiable`` rather than ``tampered``: rotation is an
operations event, not evidence of forgery. Unsigned links are
reported as such — a chain is only as strong as its weakest link,
and the report says exactly which link that is.
"""

import hmac
import os
from datetime import date
from typing import NamedTuple

from truemark.certificate_payload import payload_hash, previous_link
from truemark.certificate_signing import (
    ALGORITHM,
    KEY_ENV,
    key_fingerprint,
    seal,
    signature_for,
)
from truemark.certificates import get_certificate
from truemark.certificates_amend import certificate_chain
from truemark.store import Store


class SignatureVerdict(NamedTuple):
    certificate_id: int
    number: str
    certificate_status: str
    verdict: str  # verified | unsigned | tampered | unverifiable
    detail: str
    key_id: str = ""
    signed_on: date | None = None
    signed_by: str = ""


class SignatureSummary(NamedTuple):
    certificates: int
    signed: int
    unsigned: int
    current_unsigned: int
    key_ids: str


def _environment_key() -> bytes | None:
    raw = os.environ.get(KEY_ENV, "").strip()
    return raw.encode() if raw else None


def verify_certificate(store: Store, certificate_id: int) -> SignatureVerdict:
    """Check one certificate's seal against its live payload."""
    certificate = get_certificate(store, certificate_id)
    stored = signature_for(store, certificate_id)
    base = (certificate.id, certificate.number, certificate.status)
    if stored is None:
        return SignatureVerdict(*base, "unsigned", "no signature recorded")
    tail = (stored.key_id, stored.signed_on, stored.signed_by)
    if stored.algorithm != ALGORITHM:
        return SignatureVerdict(*base, "tampered", f"unknown algorithm {stored.algorithm}", *tail)
    if not hmac.compare_digest(payload_hash(store, certificate), stored.payload_hash):
        return SignatureVerdict(
            *base, "tampered", "payload no longer matches the signed hash", *tail
        )
    if not hmac.compare_digest(previous_link(store, certificate), stored.previous_hash):
        return SignatureVerdict(
            *base, "tampered", "predecessor link no longer matches the signed chain", *tail
        )
    key = _environment_key()
    if key is None:
        return SignatureVerdict(
            *base, "unverifiable", f"{KEY_ENV} is not set; hash chain intact", *tail
        )
    if key_fingerprint(key) != stored.key_id:
        return SignatureVerdict(
            *base, "unverifiable", "sealed under a different key; hash chain intact", *tail
        )
    expected = seal(stored.payload_hash, stored.previous_hash, key)
    if not hmac.compare_digest(expected, stored.signature):
        return SignatureVerdict(*base, "tampered", "HMAC signature mismatch", *tail)
    return SignatureVerdict(*base, "verified", "payload, chain link and HMAC all match", *tail)


def verify_chain(store: Store, certificate_id: int) -> list[SignatureVerdict]:
    """Verdict for every link of the amendment chain, oldest first."""
    return [verify_certificate(store, link.id) for link in certificate_chain(store, certificate_id)]


def chain_intact(store: Store, certificate_id: int) -> bool:
    """True only when every link in the chain verifies."""
    return all(verdict.verdict == "verified" for verdict in verify_chain(store, certificate_id))


def signature_summary(store: Store) -> SignatureSummary:
    """Signing coverage across the register, current certificates first."""
    row = store.query_one(
        "SELECT COUNT(*) AS total,"
        " SUM(CASE WHEN s.id IS NOT NULL THEN 1 ELSE 0 END) AS signed,"
        " SUM(CASE WHEN s.id IS NULL AND c.status = 'current' THEN 1 ELSE 0 END)"
        " AS current_unsigned"
        " FROM certificates c LEFT JOIN certificate_signatures s"
        " ON s.certificate_id = c.id"
    )
    keys = store.query_all("SELECT DISTINCT key_id FROM certificate_signatures ORDER BY key_id")
    total = int(row["total"]) if row is not None else 0
    signed = int(row["signed"] or 0) if row is not None else 0
    current_unsigned = int(row["current_unsigned"] or 0) if row is not None else 0
    return SignatureSummary(
        certificates=total,
        signed=signed,
        unsigned=total - signed,
        current_unsigned=current_unsigned,
        key_ids=",".join(str(key["key_id"]) for key in keys),
    )
