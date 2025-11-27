"""Canonical certificate payload and its chain link.

The payload is everything a reader relies on — identity, result,
decision rule, the frozen uncertainty snapshot and the amendment
link — in one stable structure, so its hash changes if any of it
is rewritten after issue. The previous link binds a certificate
to the payload hash of the one it supersedes (or to a genesis
constant for the first certificate in a chain).
"""

import hashlib
from decimal import Decimal

from truemark.audit_chain import canonical
from truemark.certificates import SnapshotComponent, get_certificate, list_snapshot_components
from truemark.specs import Certificate
from truemark.store import Store
from truemark.validation import decimal_text


def _decimal(value: Decimal | None) -> str | None:
    return decimal_text(value) if value is not None else None


def _component(part: SnapshotComponent) -> dict[str, object]:
    return {
        "name": part.name,
        "kind": part.kind,
        "distribution": part.distribution,
        "estimate": decimal_text(part.estimate),
        "sensitivity": decimal_text(part.sensitivity),
        "standard_uncertainty": decimal_text(part.standard_uncertainty),
        "contribution": decimal_text(part.contribution),
        "source": part.source,
    }


def certificate_payload(store: Store, certificate: Certificate) -> dict[str, object]:
    """Every field a reader relies on, in one canonical structure."""
    superseded_number = ""
    if certificate.supersedes_id is not None:
        superseded_number = get_certificate(store, certificate.supersedes_id).number
    return {
        "format": "truemark.certificate",
        "version": 1,
        "number": certificate.number,
        "job_id": certificate.job_id,
        "issued_on": certificate.issued_on.isoformat(),
        "issued_by": certificate.issued_by,
        "result": certificate.result.value,
        "next_due_on": certificate.next_due_on.isoformat(),
        "decision_rule": certificate.decision_rule,
        "combined_uncertainty": _decimal(certificate.combined_uncertainty),
        "expanded_uncertainty": _decimal(certificate.expanded_uncertainty),
        "coverage_factor": _decimal(certificate.coverage_factor),
        "uncertainty_unit": certificate.uncertainty_unit,
        "supersedes_number": superseded_number,
        "amendment_reason": certificate.amendment_reason,
        "reissue_kind": certificate.reissue_kind,
        "budget_components": [
            _component(part) for part in list_snapshot_components(store, certificate.id)
        ],
    }


def payload_hash(store: Store, certificate: Certificate) -> str:
    body = canonical(certificate_payload(store, certificate))
    return hashlib.sha256(body.encode()).hexdigest()


def previous_link(store: Store, certificate: Certificate) -> str:
    """Hash this certificate binds to: its predecessor, or genesis."""
    if certificate.supersedes_id is None:
        return hashlib.sha256(b"truemark.certificate-chain.v1:genesis").hexdigest()
    predecessor = get_certificate(store, certificate.supersedes_id)
    return payload_hash(store, predecessor)
