"""HMAC signing of certificate payloads over the amendment chain.

Signing seals the payload hash and the previous chain link with
HMAC-SHA256 under a key read from the
``TRUEMARK_CERTIFICATE_SIGNING_KEY`` environment variable only.
The key is never stored; the row keeps a short fingerprint
(``key_id``) so a rotated key is recognisable without exposing it.
"""

import hashlib
import hmac
import os
from datetime import date
from typing import NamedTuple

from truemark import records
from truemark.certificate_payload import payload_hash, previous_link
from truemark.certificates import get_certificate
from truemark.dates import parse_date
from truemark.errors import BlockedError, ConflictError
from truemark.store import Store

KEY_ENV = "TRUEMARK_CERTIFICATE_SIGNING_KEY"
ALGORITHM = "hmac-sha256"
_MIN_KEY_LENGTH = 16
_COLUMNS = (
    "id, certificate_id, algorithm, key_id, payload_hash, previous_hash,"
    " signature, signed_on, signed_by"
)


class CertificateSignature(NamedTuple):
    id: int
    certificate_id: int
    algorithm: str
    key_id: str
    payload_hash: str
    previous_hash: str
    signature: str
    signed_on: date
    signed_by: str


def signing_key() -> bytes:
    """The operator key from the environment, or a loud refusal."""
    raw = os.environ.get(KEY_ENV, "").strip()
    if len(raw) < _MIN_KEY_LENGTH:
        raise BlockedError(
            f"{KEY_ENV} must be set to at least {_MIN_KEY_LENGTH} characters to sign"
        )
    return raw.encode()


def key_fingerprint(key: bytes) -> str:
    """Short non-secret identifier for the key that produced a seal."""
    return hashlib.sha256(key).hexdigest()[:12]


def seal(payload_digest: str, previous_digest: str, key: bytes) -> str:
    message = f"{ALGORITHM}\n{previous_digest}\n{payload_digest}"
    return hmac.new(key, message.encode(), hashlib.sha256).hexdigest()


def sign_certificate(
    store: Store, *, actor: str, certificate_id: int, signed_on: str
) -> CertificateSignature:
    """Seal one certificate; re-signing and void certificates refuse."""
    day = parse_date("signed_on", signed_on)
    key = signing_key()
    with store.mutation(actor) as actor:
        certificate = get_certificate(store, certificate_id)
        if certificate.status == "void":
            raise BlockedError(f"certificate {certificate.number} is void and cannot be signed")
        if day < certificate.issued_on:
            raise BlockedError(
                f"signed_on {day} is before certificate issue {certificate.issued_on}"
            )
        existing = store.query_one(
            "SELECT id FROM certificate_signatures WHERE certificate_id = ?", (certificate_id,)
        )
        if existing is not None:
            raise ConflictError(f"certificate {certificate.number} is already signed")
        digest = payload_hash(store, certificate)
        previous = previous_link(store, certificate)
        signature_id = records.insert_fields(
            store,
            "certificate_signatures",
            {
                "certificate_id": certificate_id,
                "algorithm": ALGORITHM,
                "key_id": key_fingerprint(key),
                "payload_hash": digest,
                "previous_hash": previous,
                "signature": seal(digest, previous, key),
                "signed_on": day.isoformat(),
                "signed_by": actor,
            },
        )
        records.audit_change(
            store, actor, "certificate.sign", "certificate", certificate_id, certificate.number
        )
    return get_signature(store, signature_id)


def get_signature(store: Store, signature_id: int) -> CertificateSignature:
    return records.get_record(
        store, CertificateSignature, "certificate_signatures", _COLUMNS, signature_id, "signature"
    )


def signature_for(store: Store, certificate_id: int) -> CertificateSignature | None:
    """The stored seal for a certificate, or None when unsigned."""
    get_certificate(store, certificate_id)
    return records.get_optional(
        store,
        CertificateSignature,
        "certificate_signatures",
        _COLUMNS,
        "certificate_id",
        certificate_id,
    )
