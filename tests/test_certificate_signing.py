import pytest

from helpers import ACTOR, make_completed_job
from truemark.certificate_payload import certificate_payload, payload_hash, previous_link
from truemark.certificate_signature_verify import (
    chain_intact,
    signature_summary,
    verify_certificate,
    verify_chain,
)
from truemark.certificate_signing import (
    KEY_ENV,
    key_fingerprint,
    sign_certificate,
    signature_for,
)
from truemark.certificates import get_certificate, issue_certificate
from truemark.certificates_amend import amend_certificate, void_certificate
from truemark.errors import BlockedError, ConflictError
from truemark.specs import Certificate
from truemark.store import Store

KEY = "test-signing-key-0123456789"


@pytest.fixture()
def signing_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(KEY_ENV, KEY)


def make_certificate(store: Store, number: str = "CERT-1") -> Certificate:
    job = make_completed_job(store, code=f"JOB-{number}")
    return issue_certificate(
        store, actor=ACTOR, job_id=job.id, number=number, issued_on="2026-12-11"
    )


def test_sign_and_verify_round_trip(store: Store, signing_env: None) -> None:
    certificate = make_certificate(store)
    assert signature_for(store, certificate.id) is None
    assert verify_certificate(store, certificate.id).verdict == "unsigned"
    signed = sign_certificate(
        store, actor=ACTOR, certificate_id=certificate.id, signed_on="2026-12-12"
    )
    assert signed.algorithm == "hmac-sha256"
    assert signed.key_id == key_fingerprint(KEY.encode()) and KEY not in signed.signature
    verdict = verify_certificate(store, certificate.id)
    assert verdict.verdict == "verified"
    assert verdict.signed_by == ACTOR
    assert chain_intact(store, certificate.id)


def test_signing_refuses_without_env_key(store: Store, monkeypatch: pytest.MonkeyPatch) -> None:
    certificate = make_certificate(store)
    monkeypatch.delenv(KEY_ENV, raising=False)
    with pytest.raises(BlockedError, match="must be set"):
        sign_certificate(store, actor=ACTOR, certificate_id=certificate.id, signed_on="2026-12-12")
    monkeypatch.setenv(KEY_ENV, "short")
    with pytest.raises(BlockedError, match="at least 16"):
        sign_certificate(store, actor=ACTOR, certificate_id=certificate.id, signed_on="2026-12-12")


def test_signing_refuses_resign_void_and_early_date(store: Store, signing_env: None) -> None:
    certificate = make_certificate(store)
    with pytest.raises(BlockedError, match="before certificate issue"):
        sign_certificate(store, actor=ACTOR, certificate_id=certificate.id, signed_on="2026-12-10")
    sign_certificate(store, actor=ACTOR, certificate_id=certificate.id, signed_on="2026-12-12")
    with pytest.raises(ConflictError, match="already signed"):
        sign_certificate(store, actor=ACTOR, certificate_id=certificate.id, signed_on="2026-12-13")
    voided = void_certificate(store, actor=ACTOR, certificate_id=certificate.id, reason="bad print")
    assert voided.status == "void"
    other = make_certificate(store, "CERT-2")
    void_certificate(store, actor=ACTOR, certificate_id=other.id, reason="duplicate")
    with pytest.raises(BlockedError, match="void"):
        sign_certificate(store, actor=ACTOR, certificate_id=other.id, signed_on="2026-12-12")


def test_tampered_payload_is_detected(store: Store, signing_env: None) -> None:
    certificate = make_certificate(store)
    sign_certificate(store, actor=ACTOR, certificate_id=certificate.id, signed_on="2026-12-12")
    store.execute("UPDATE certificates SET result = 'fail' WHERE id = ?", (certificate.id,))
    verdict = verify_certificate(store, certificate.id)
    assert verdict.verdict == "tampered"
    assert "payload" in verdict.detail


def test_tampered_signature_is_detected(store: Store, signing_env: None) -> None:
    certificate = make_certificate(store)
    sign_certificate(store, actor=ACTOR, certificate_id=certificate.id, signed_on="2026-12-12")
    store.execute(
        "UPDATE certificate_signatures SET signature = ? WHERE certificate_id = ?",
        ("0" * 64, certificate.id),
    )
    verdict = verify_certificate(store, certificate.id)
    assert verdict.verdict == "tampered"
    assert "HMAC" in verdict.detail


def test_amendment_chain_binds_predecessor(store: Store, signing_env: None) -> None:
    original = make_certificate(store)
    sign_certificate(store, actor=ACTOR, certificate_id=original.id, signed_on="2026-12-12")
    replacement = amend_certificate(
        store,
        actor=ACTOR,
        certificate_id=original.id,
        number="CERT-1A",
        issued_on="2026-12-15",
        reason="wrong unit",
    )
    payload = certificate_payload(store, get_certificate(store, replacement.id))
    assert payload["supersedes_number"] == "CERT-1"
    assert previous_link(store, get_certificate(store, replacement.id)) == payload_hash(
        store, get_certificate(store, original.id)
    )
    sign_certificate(store, actor=ACTOR, certificate_id=replacement.id, signed_on="2026-12-15")
    verdicts = verify_chain(store, replacement.id)
    assert [v.number for v in verdicts] == ["CERT-1", "CERT-1A"]
    assert all(v.verdict == "verified" for v in verdicts)
    store.execute("UPDATE certificates SET issued_by = 'mallory' WHERE id = ?", (original.id,))
    verdicts = verify_chain(store, replacement.id)
    assert verdicts[0].verdict == "tampered"
    assert verdicts[1].verdict == "tampered"
    assert not chain_intact(store, replacement.id)


def test_verify_without_or_with_wrong_key_is_unverifiable(
    store: Store, signing_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    certificate = make_certificate(store)
    sign_certificate(store, actor=ACTOR, certificate_id=certificate.id, signed_on="2026-12-12")
    monkeypatch.delenv(KEY_ENV)
    assert verify_certificate(store, certificate.id).verdict == "unverifiable"
    monkeypatch.setenv(KEY_ENV, "rotated-signing-key-987654321")
    verdict = verify_certificate(store, certificate.id)
    assert verdict.verdict == "unverifiable"
    assert "different key" in verdict.detail


def test_signature_summary_counts_coverage(store: Store, signing_env: None) -> None:
    first = make_certificate(store)
    make_certificate(store, "CERT-2")
    sign_certificate(store, actor=ACTOR, certificate_id=first.id, signed_on="2026-12-12")
    summary = signature_summary(store)
    assert summary.certificates == 2
    assert summary.signed == 1
    assert summary.unsigned == 1
    assert summary.current_unsigned == 1
    assert summary.key_ids == key_fingerprint(KEY.encode())
