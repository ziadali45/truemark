"""Certificate amendment and voiding."""

import pytest

from helpers import ACTOR
from truemark.certificates import get_certificate, issue_certificate
from truemark.certificates_amend import (
    amend_certificate,
    certificate_chain,
    current_certificate,
    void_certificate,
)
from truemark.errors import BlockedError
from truemark.specs import CalibrationJob
from truemark.store import Store


def test_amend_supersedes_and_chains(store: Store, completed_job: CalibrationJob) -> None:
    original = issue_certificate(
        store, actor=ACTOR, job_id=completed_job.id, number="CERT-1", issued_on="2026-12-10"
    )
    replacement = amend_certificate(
        store,
        actor=ACTOR,
        certificate_id=original.id,
        number="CERT-1A",
        issued_on="2026-12-12",
        reason="customer name corrected",
    )
    assert replacement.supersedes_id == original.id
    assert replacement.amendment_reason == "customer name corrected"
    assert replacement.status == "current"
    assert get_certificate(store, original.id).status == "superseded"
    current = current_certificate(store, completed_job.id)
    assert current is not None and current.number == "CERT-1A"
    chain = certificate_chain(store, replacement.id)
    assert [cert.number for cert in chain] == ["CERT-1", "CERT-1A"]
    with pytest.raises(BlockedError):
        amend_certificate(
            store,
            actor=ACTOR,
            certificate_id=original.id,
            number="CERT-1B",
            issued_on="2026-12-13",
            reason="again",
        )


def test_void_certificate(store: Store, completed_job: CalibrationJob) -> None:
    certificate = issue_certificate(
        store, actor=ACTOR, job_id=completed_job.id, number="CERT-2", issued_on="2026-12-10"
    )
    voided = void_certificate(
        store, actor=ACTOR, certificate_id=certificate.id, reason="issued in error"
    )
    assert voided.status == "void"
    assert current_certificate(store, completed_job.id) is None
