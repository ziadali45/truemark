"""Certificate reissue chains, lineage, circulation, resolution."""

import pytest

from helpers import ACTOR, make_completed_job
from truemark.certificates import get_certificate, issue_certificate
from truemark.certificates_amend import amend_certificate, void_certificate
from truemark.certificates_reissue import (
    circulation_report,
    lineage,
    reissue_certificate,
    resolve_current,
)
from truemark.errors import BlockedError, ValidationError
from truemark.store import Store
from truemark.verification import issue_code
from truemark.verification_check import verify_code


def _issued(store: Store, number: str = "CERT-1") -> int:
    job = make_completed_job(store, code=f"JOB-{number}")
    cert = issue_certificate(
        store, actor=ACTOR, job_id=job.id, number=number, issued_on="2026-12-10"
    )
    return cert.id


def test_reissue_supersedes_with_kind_and_reason(store: Store) -> None:
    original_id = _issued(store)
    successor = reissue_certificate(
        store,
        actor=ACTOR,
        certificate_id=original_id,
        kind="lost",
        number="CERT-1R",
        issued_on="2026-12-15",
        reason="printout lost in transit",
    )
    assert successor.status == "current"
    assert successor.supersedes_id == original_id
    assert successor.reissue_kind == "lost"
    assert successor.amendment_reason == "printout lost in transit"
    predecessor = get_certificate(store, original_id)
    assert predecessor.status == "superseded"
    assert predecessor.superseded_on is not None
    assert predecessor.superseded_on.isoformat() == "2026-12-15"
    with pytest.raises(BlockedError):
        reissue_certificate(
            store,
            actor=ACTOR,
            certificate_id=original_id,
            kind="reissue",
            number="CERT-1X",
            issued_on="2026-12-16",
            reason="again",
        )


def test_reissue_refuses_bad_kind_and_early_date(store: Store) -> None:
    original_id = _issued(store)
    with pytest.raises(ValidationError):
        reissue_certificate(
            store,
            actor=ACTOR,
            certificate_id=original_id,
            kind="forgery",
            number="CERT-2",
            issued_on="2026-12-15",
            reason="nope",
        )
    with pytest.raises(ValidationError):
        reissue_certificate(
            store,
            actor=ACTOR,
            certificate_id=original_id,
            kind="damaged",
            number="CERT-2",
            issued_on="2026-12-01",
            reason="torn",
        )
    assert get_certificate(store, original_id).status == "current"


def test_lineage_and_resolve_across_amend_and_reissue(store: Store) -> None:
    original_id = _issued(store)
    amended = amend_certificate(
        store,
        actor=ACTOR,
        certificate_id=original_id,
        number="CERT-1A",
        issued_on="2026-12-12",
        reason="name corrected",
    )
    assert amended.reissue_kind == "amendment"
    reissued = reissue_certificate(
        store,
        actor=ACTOR,
        certificate_id=amended.id,
        kind="damaged",
        number="CERT-1B",
        issued_on="2026-12-18",
        reason="water damage",
    )
    entries = lineage(store, original_id)
    assert [entry.number for entry in entries] == ["CERT-1", "CERT-1A", "CERT-1B"]
    assert [entry.position for entry in entries] == [1, 2, 3]
    assert entries[0].superseded_by_number == "CERT-1A"
    assert entries[1].supersedes_number == "CERT-1"
    assert entries[-1].is_current
    current = resolve_current(store, original_id)
    assert current is not None and current.id == reissued.id
    void_certificate(store, actor=ACTOR, certificate_id=reissued.id, reason="withdrawn")
    assert resolve_current(store, original_id) is None


def test_verification_of_superseded_resolves_to_current(store: Store) -> None:
    original_id = _issued(store)
    code = issue_code(store, actor=ACTOR, certificate_id=original_id, issued_on="2026-12-11")
    before = verify_code(store, presented=code.code, checked_on="2026-12-12", channel="qr")
    assert before.outcome == "valid"
    assert before.current_certificate_number == "CERT-1"
    reissue_certificate(
        store,
        actor=ACTOR,
        certificate_id=original_id,
        kind="reissue",
        number="CERT-1R",
        issued_on="2026-12-15",
        reason="customer requested fresh copy",
    )
    after = verify_code(store, presented=code.code, checked_on="2026-12-20", channel="qr")
    assert after.outcome == "superseded"
    assert after.current_certificate_number == "CERT-1R"
    assert after.superseded_by_number == "CERT-1R"
    assert after.chain_length == 2
    rows = circulation_report(store)
    assert len(rows) == 1
    assert rows[0].number == "CERT-1"
    assert rows[0].current_number == "CERT-1R"
    assert rows[0].presentations == 1
    assert circulation_report(store, since="2026-12-21") == []
