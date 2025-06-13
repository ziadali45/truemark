"""Certificate verification codes.

A verification code lets anyone holding a printed certificate
confirm it matches the laboratory record without an account.
The code is derived deterministically from the certificate's
number, issue date, result and next due date, so re-deriving it
from a tampered printout yields a different code. A short check
digit pair catches transcription errors before lookup. Codes
can be revoked (for example after a reprint) without touching
the certificate itself; verification then reports the revocation
rather than pretending the certificate never existed.
"""

import hashlib
from datetime import date
from typing import NamedTuple

from truemark import records
from truemark.certificates import get_certificate
from truemark.dates import parse_date
from truemark.errors import BlockedError, ValidationError
from truemark.specs import Certificate
from truemark.store import Store
from truemark.validation import require_text


class VerificationCode(NamedTuple):
    id: int
    certificate_id: int
    code: str
    check_digits: str
    issued_on: date
    issued_by: str
    revoked_on: date | None
    revoked_by: str
    revoke_reason: str
    status: str


CODE_COLUMNS = (
    "id, certificate_id, code, check_digits, issued_on, issued_by, "
    "revoked_on, revoked_by, revoke_reason, status"
)
_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"


def derive_code(certificate: Certificate) -> tuple[str, str]:
    """Deterministic code and check digits for a certificate record."""
    material = "|".join(
        [
            certificate.number,
            certificate.issued_on.isoformat(),
            certificate.result,
            certificate.next_due_on.isoformat() if certificate.next_due_on else "",
            certificate.issued_by,
        ]
    )
    digest = hashlib.sha256(material.encode("utf-8")).digest()
    symbols = "".join(_ALPHABET[byte % len(_ALPHABET)] for byte in digest[:12])
    grouped = "-".join((symbols[:4], symbols[4:8], symbols[8:12]))
    check = f"{sum(digest) % 97:02d}"
    return f"TM-{grouped}", check


def normalize_code(presented: str) -> str:
    cleaned = presented.strip().upper().replace(" ", "")
    if not cleaned.startswith("TM-"):
        cleaned = f"TM-{cleaned}"
    return cleaned


def issue_code(
    store: Store, *, actor: str, certificate_id: int, issued_on: str
) -> VerificationCode:
    day = parse_date("issued_on", issued_on)
    certificate = get_certificate(store, certificate_id)
    if certificate.status != "current":
        raise BlockedError(
            f"certificate {certificate.number} is {certificate.status}; "
            "only current certificates get verification codes"
        )
    if day < certificate.issued_on:
        raise ValidationError("issued_on must not be before the certificate issue date")
    code, check = derive_code(certificate)
    with store.mutation(actor) as actor:
        active = store.query_one(
            "SELECT id FROM verification_codes WHERE certificate_id = ? AND status = 'active'",
            (certificate_id,),
        )
        if active is not None:
            raise BlockedError(f"certificate {certificate.number} already has an active code")
        code_id = records.insert_fields(
            store,
            "verification_codes",
            {
                "certificate_id": certificate_id,
                "code": code,
                "check_digits": check,
                "issued_on": day.isoformat(),
                "issued_by": actor,
            },
        )
        records.audit_change(store, actor, "verification.issue", "verification_code", code_id, code)
    return get_code(store, code_id)


def get_code(store: Store, code_id: int) -> VerificationCode:
    return records.get_record(
        store, VerificationCode, "verification_codes", CODE_COLUMNS, code_id, "verification code"
    )


def revoke_code(
    store: Store, *, actor: str, code_id: int, revoked_on: str, reason: str
) -> VerificationCode:
    day = parse_date("revoked_on", revoked_on)
    with store.mutation(actor) as actor:
        existing = get_code(store, code_id)
        records.require_status("verification code", existing.code, existing.status, "active")
        if day < existing.issued_on:
            raise ValidationError("revoked_on must not be before issued_on")
        records.update_fields(
            store,
            "verification_codes",
            code_id,
            {
                "status": "revoked",
                "revoked_on": day.isoformat(),
                "revoked_by": actor,
                "revoke_reason": require_text("reason", reason, max_length=500),
            },
        )
        records.audit_change(
            store, actor, "verification.revoke", "verification_code", code_id, existing.code
        )
    return get_code(store, code_id)
