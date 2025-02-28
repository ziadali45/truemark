"""Technician certification lifecycle.

External certifications (for example pressure-equipment or
electrical-safety credentials) sit alongside internal competency
records: they are issued by a third party, expire on a fixed
date, and can be revoked before expiry.
"""

from datetime import date
from typing import NamedTuple

from truemark.dates import parse_date
from truemark.errors import BlockedError, ValidationError
from truemark.records import (
    audit_change,
    ensure_unique_code,
    get_record,
    insert_fields,
    list_filtered,
    list_records,
    require_status,
    update_fields,
    validate_status,
)
from truemark.store import Store
from truemark.technicians import get_technician
from truemark.validation import require_code, require_text


class Certification(NamedTuple):
    id: int
    code: str
    technician_id: int
    title: str
    issuer: str
    issued_on: date
    expires_on: date
    status: str
    revoked_on: date | None
    revoke_reason: str


_COLUMNS = (
    "id, code, technician_id, title, issuer, issued_on, expires_on,"
    " status, revoked_on, revoke_reason"
)


def record_certification(
    store: Store,
    *,
    actor: str,
    code: str,
    technician_id: int,
    title: str,
    issued_on: str,
    expires_on: str,
    issuer: str = "",
) -> Certification:
    technician = get_technician(store, technician_id)
    if not technician.active:
        raise BlockedError(f"technician {technician.code} is inactive")
    issued = parse_date("issued_on", issued_on)
    expires = parse_date("expires_on", expires_on)
    if expires <= issued:
        raise ValidationError("expires_on must be after issued_on")
    cleaned = require_code("code", code)
    with store.mutation(actor) as actor:
        ensure_unique_code(store, "technician_certifications", cleaned, "certification")
        cert_id = insert_fields(
            store,
            "technician_certifications",
            {
                "code": cleaned,
                "technician_id": technician_id,
                "title": require_text("title", title, max_length=160),
                "issuer": issuer.strip(),
                "issued_on": issued.isoformat(),
                "expires_on": expires.isoformat(),
            },
        )
        detail = f"{cleaned}:{technician.code}:until {expires}"
        audit_change(store, actor, "certification.record", "technician", technician_id, detail)
    return get_certification(store, cert_id)


def get_certification(store: Store, certification_id: int) -> Certification:
    return get_record(
        store,
        Certification,
        "technician_certifications",
        _COLUMNS,
        certification_id,
        "certification",
    )


def list_certifications(
    store: Store,
    *,
    technician_id: int | None = None,
    status: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> list[Certification]:
    if technician_id is not None:
        get_technician(store, technician_id)
    if status is not None:
        validate_status("certification", status, ("active", "revoked"))
    return list_filtered(
        store,
        Certification,
        "technician_certifications",
        _COLUMNS,
        [("technician_id", technician_id), ("status", status)],
        "expires_on, code",
        (limit, offset),
    )


def revoke_certification(
    store: Store, *, actor: str, certification_id: int, revoked_on: str, reason: str
) -> Certification:
    day = parse_date("revoked_on", revoked_on)
    with store.mutation(actor) as actor:
        cert = get_certification(store, certification_id)
        require_status("certification", cert.code, cert.status, "active")
        update_fields(
            store,
            "technician_certifications",
            certification_id,
            {
                "status": "revoked",
                "revoked_on": day.isoformat(),
                "revoke_reason": require_text("reason", reason),
            },
        )
        audit_change(
            store, actor, "certification.revoke", "technician", cert.technician_id, cert.code
        )
    return get_certification(store, certification_id)


def current_certifications(store: Store, technician_id: int, *, on: date) -> list[Certification]:
    """Active certifications in force for a technician on ``on``."""
    return list_records(
        store,
        Certification,
        f"SELECT {_COLUMNS} FROM technician_certifications"
        " WHERE technician_id = ? AND status = 'active'"
        " AND issued_on <= ? AND expires_on >= ? ORDER BY expires_on, code",
        (technician_id, on.isoformat(), on.isoformat()),
    )
