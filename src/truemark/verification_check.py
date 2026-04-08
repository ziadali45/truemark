"""Checking presented verification codes and QR payloads."""

import json
from datetime import date
from typing import NamedTuple
from urllib.parse import quote

from truemark import records
from truemark.certificates import get_certificate
from truemark.certificates_reissue import lineage, resolve_current
from truemark.dates import parse_date
from truemark.store import Store
from truemark.verification import CODE_COLUMNS, VerificationCode, get_code, normalize_code


class VerificationResult(NamedTuple):
    outcome: str
    code: str
    certificate_number: str
    result: str
    issued_on: date | None
    next_due_on: date | None
    certificate_status: str
    check_digits: str
    current_certificate_number: str = ""
    chain_length: int = 1
    superseded_by_number: str = ""


def qr_payload(store: Store, code_id: int) -> dict[str, object]:
    """Payload a QR code on the printed certificate should carry.

    The payload is deliberately small: the code, its check digits
    and the certificate number, so a scanner can present the code
    for checking without trusting anything else printed nearby.
    """
    code = get_code(store, code_id)
    certificate = get_certificate(store, code.certificate_id)
    payload = {
        "type": "truemark.certificate",
        "code": code.code,
        "check": code.check_digits,
        "certificate": certificate.number,
    }
    return {
        **payload,
        "uri": f"truemark://verify/{quote(code.code)}?check={code.check_digits}",
        "json": json.dumps(payload, sort_keys=True, separators=(",", ":")),
    }


def list_codes(
    store: Store,
    *,
    certificate_id: int | None = None,
    status: str | None = None,
    limit: int | None = None,
    offset: int = 0,
) -> list[VerificationCode]:
    records.validate_status("verification code", status, ("active", "revoked"))
    filters = [("certificate_id", certificate_id), ("status", status)]
    return records.list_filtered(
        store,
        VerificationCode,
        "verification_codes",
        CODE_COLUMNS,
        filters,
        "issued_on DESC, code",
        page=(limit, offset),
    )


def verify_code(
    store: Store, *, presented: str, checked_on: str, channel: str = ""
) -> VerificationResult:
    """Check a presented code and log the attempt either way.

    Unknown codes are logged too: a run of unknown presentations
    is exactly the signal that forged certificates are circulating.
    """
    day = parse_date("checked_on", checked_on)
    normalized = normalize_code(presented)
    row = store.query_one(
        f"SELECT {CODE_COLUMNS} FROM verification_codes WHERE code = ?", (normalized,)
    )
    if row is None:
        outcome, code_id = "unknown", None
        result = VerificationResult(outcome, normalized, "", "", None, None, "", "")
    else:
        code = records.from_row(VerificationCode, row)
        certificate = get_certificate(store, code.certificate_id)
        if code.status == "revoked":
            outcome = "revoked"
        elif certificate.status != "current":
            outcome = certificate.status
        else:
            outcome = "valid"
        code_id = code.id
        # A presented superseded certificate resolves through its
        # chain to the certificate now in force, so the holder is
        # pointed at the successor instead of a dead end.
        entries = lineage(store, certificate.id)
        current = resolve_current(store, certificate.id)
        mine = next(entry for entry in entries if entry.certificate_id == certificate.id)
        result = VerificationResult(
            outcome,
            code.code,
            certificate.number,
            certificate.result,
            certificate.issued_on,
            certificate.next_due_on,
            certificate.status,
            code.check_digits,
            current.number if current else "",
            len(entries),
            mine.superseded_by_number,
        )
    # A presented-code check is a public, unauthenticated event,
    # not an actor mutation: log it in a plain transaction so the
    # actor registry neither refuses it nor gains a constant
    # pseudo-actor in the audit trail.
    with store.transaction():
        records.insert_fields(
            store,
            "verification_checks",
            {
                "verification_code_id": code_id,
                "presented_code": normalized,
                "checked_on": day.isoformat(),
                "outcome": outcome,
                "channel": channel.strip()[:100],
            },
        )
    return result


def verification_summary(store: Store) -> dict[str, object]:
    rows = store.query_all(
        "SELECT outcome, COUNT(*) AS checks FROM verification_checks"
        " GROUP BY outcome ORDER BY outcome"
    )
    by_outcome = {str(row["outcome"]): int(row["checks"]) for row in rows}
    active = records.require_row(
        store,
        "SELECT COUNT(*) AS total FROM verification_codes WHERE status = 'active'",
        (),
        "verification count query returned no row",
    )
    return {
        "active_codes": int(active["total"]),
        "checks_by_outcome": by_outcome,
        "total_checks": sum(by_outcome.values()),
    }
