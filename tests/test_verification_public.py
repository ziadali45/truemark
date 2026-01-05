"""Public lookup: verdicts, code status, forgery signal, refusals."""

import pytest

from helpers import ACTOR, make_completed_job
from truemark.certificates import issue_certificate
from truemark.errors import NotFoundError, ValidationError
from truemark.store import Store
from truemark.verification import issue_code, revoke_code
from truemark.verification_check import verify_code
from truemark.verification_public import lookup_verdict_counts, public_lookup


def _certificate(store: Store, number: str = "CERT-2026-001") -> int:
    job = make_completed_job(store, code=f"JOB-{number}")
    certificate = issue_certificate(
        store, actor=ACTOR, job_id=job.id, number=number, issued_on="2026-12-11"
    )
    return certificate.id


def test_lookup_in_force_with_no_code(store: Store) -> None:
    _certificate(store)
    found = public_lookup(store, number="CERT-2026-001", as_of="2026-12-20")
    assert found.verdict == "in_force"
    assert found.status == "current"
    assert found.result == "pass"
    assert found.days_to_due > 300
    assert found.verification_code_status == "none"
    assert found.current_number == "CERT-2026-001"
    assert found.forgery_signal is False


def test_lookup_past_due_after_next_due_date(store: Store) -> None:
    _certificate(store)
    found = public_lookup(store, number="CERT-2026-001", as_of="2028-01-01")
    assert found.verdict == "past_due"
    assert found.days_to_due < 0


def test_lookup_reports_active_then_revoked_code(store: Store) -> None:
    certificate_id = _certificate(store)
    code = issue_code(store, actor=ACTOR, certificate_id=certificate_id, issued_on="2026-12-11")
    active = public_lookup(store, number="CERT-2026-001", as_of="2026-12-20")
    assert active.verification_code_status == "active"
    revoke_code(store, actor=ACTOR, code_id=code.id, revoked_on="2026-12-15", reason="reprint")
    revoked = public_lookup(store, number="CERT-2026-001", as_of="2026-12-20")
    assert revoked.verification_code_status == "revoked"
    assert revoked.verdict == "in_force"


def test_unknown_burst_trips_forgery_signal(store: Store) -> None:
    _certificate(store)
    for index in range(5):
        verify_code(store, presented=f"TM-FAKE-{index}", checked_on="2026-12-19")
    found = public_lookup(store, number="CERT-2026-001", as_of="2026-12-20")
    assert found.unknown_checks_in_window == 5
    assert found.checks_in_window == 5
    assert found.forgery_signal is True
    calm = public_lookup(store, number="CERT-2026-001", as_of="2026-12-20", unknown_threshold=6)
    assert calm.forgery_signal is False
    old = public_lookup(store, number="CERT-2026-001", as_of="2027-03-01", window_days=30)
    assert old.unknown_checks_in_window == 0


def test_lookup_unknown_number_and_bad_arguments_refused(store: Store) -> None:
    with pytest.raises(NotFoundError, match="not found"):
        public_lookup(store, number="CERT-NOPE", as_of="2026-12-20")
    _certificate(store)
    with pytest.raises(ValidationError):
        public_lookup(store, number="  ", as_of="2026-12-20")
    with pytest.raises(ValidationError, match="window_days"):
        public_lookup(store, number="CERT-2026-001", as_of="2026-12-20", window_days=0)
    with pytest.raises(ValidationError, match="unknown_threshold"):
        public_lookup(store, number="CERT-2026-001", as_of="2026-12-20", unknown_threshold=0)


def test_verdict_counts_split_register(store: Store) -> None:
    _certificate(store, number="CERT-A")
    _certificate(store, number="CERT-B")
    counts = lookup_verdict_counts(store, as_of="2026-12-20")
    assert counts == {"in_force": 2, "past_due": 0, "superseded": 0, "void": 0}
    later = lookup_verdict_counts(store, as_of="2028-06-01")
    assert later["past_due"] == 2 and later["in_force"] == 0
