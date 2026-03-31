"""Certificate verification codes, checking and QR payload."""

import pytest

from helpers import ACTOR, make_completed_job
from truemark.actors import register_actor
from truemark.certificates import issue_certificate
from truemark.errors import BlockedError, ValidationError
from truemark.store import Store
from truemark.verification import derive_code, issue_code, normalize_code, revoke_code
from truemark.verification_check import list_codes, qr_payload, verification_summary, verify_code


def make_certificate(store: Store) -> int:
    job = make_completed_job(store)
    certificate = issue_certificate(
        store, actor=ACTOR, job_id=job.id, number="CERT-1", issued_on="2026-12-11"
    )
    return certificate.id


def test_issue_and_verify_code(store: Store) -> None:
    certificate_id = make_certificate(store)
    code = issue_code(store, actor=ACTOR, certificate_id=certificate_id, issued_on="2026-12-11")
    assert code.code.startswith("TM-")
    assert len(code.check_digits) == 2
    assert normalize_code(code.code.lower()) == code.code
    result = verify_code(store, presented=code.code, checked_on="2026-12-20", channel="qr")
    assert result.outcome == "valid"
    assert result.certificate_number == "CERT-1"
    assert result.result == "pass"
    payload = qr_payload(store, code.id)
    assert payload["code"] == code.code
    assert str(payload["uri"]).startswith("truemark://verify/TM-")
    assert [item.code for item in list_codes(store, status="active")] == [code.code]
    with pytest.raises(BlockedError):
        issue_code(store, actor=ACTOR, certificate_id=certificate_id, issued_on="2026-12-12")


def test_unknown_and_revoked_codes(store: Store) -> None:
    certificate_id = make_certificate(store)
    code = issue_code(store, actor=ACTOR, certificate_id=certificate_id, issued_on="2026-12-11")
    unknown = verify_code(store, presented="TM-AAAA-AAAA-AAAA", checked_on="2026-12-20")
    assert unknown.outcome == "unknown"
    revoked = revoke_code(
        store, actor="bob", code_id=code.id, revoked_on="2026-12-21", reason="reprint"
    )
    assert revoked.status == "revoked"
    result = verify_code(store, presented=code.code, checked_on="2026-12-22")
    assert result.outcome == "revoked"
    summary = verification_summary(store)
    assert summary["active_codes"] == 0
    assert summary["total_checks"] == 2
    with pytest.raises(BlockedError):
        revoke_code(store, actor="bob", code_id=code.id, revoked_on="2026-12-22", reason="again")


def test_code_derivation_is_deterministic(store: Store) -> None:
    certificate_id = make_certificate(store)
    from truemark.certificates import get_certificate

    certificate = get_certificate(store, certificate_id)
    first = derive_code(certificate)
    assert derive_code(certificate) == first
    tampered = certificate._replace(result="fail")
    assert derive_code(tampered) != first
    with pytest.raises(ValidationError):
        issue_code(store, actor=ACTOR, certificate_id=certificate_id, issued_on="2026-12-01")


def test_verify_code_works_with_actor_registry_in_use(store: Store) -> None:
    certificate_id = make_certificate(store)
    code = issue_code(store, actor=ACTOR, certificate_id=certificate_id, issued_on="2026-12-11")
    register_actor(store, actor=ACTOR, code=ACTOR, name="Alice", role="admin")
    result = verify_code(store, presented=code.code, checked_on="2026-12-20")
    assert result.outcome == "valid"
    assert verification_summary(store)["total_checks"] == 1
