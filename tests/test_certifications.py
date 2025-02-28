"""Certifications and training records."""

from datetime import date

import pytest

from helpers import ACTOR, make_technician
from truemark.certifications import (
    current_certifications,
    list_certifications,
    record_certification,
    revoke_certification,
)
from truemark.certifications_report import credential_coverage, expiring_credentials
from truemark.errors import ValidationError
from truemark.store import Store
from truemark.training import list_training, record_training, training_summary


def test_certification_lifecycle_and_expiry_report(store: Store) -> None:
    tech = make_technician(store)
    cert = record_certification(
        store,
        actor=ACTOR,
        code="CERT-1",
        technician_id=tech.id,
        title="Pressure safety",
        issuer="National Board",
        issued_on="2025-06-01",
        expires_on="2026-06-01",
    )
    assert cert.status == "active"
    current = current_certifications(store, tech.id, on=date(2026, 1, 1))
    assert [c.code for c in current] == ["CERT-1"]
    assert current_certifications(store, tech.id, on=date(2026, 7, 1)) == []
    expiring = expiring_credentials(store, as_of="2026-05-01", within_days=90)
    assert len(expiring) == 1
    assert expiring[0].kind == "certification"
    assert expiring[0].days_left == 31
    assert expiring[0].expired is False
    coverage = credential_coverage(store, as_of="2026-05-01")
    assert coverage["certifications_current"] == 1
    revoked = revoke_certification(
        store,
        actor=ACTOR,
        certification_id=cert.id,
        revoked_on="2026-05-10",
        reason="Issuer withdrew it",
    )
    assert revoked.status == "revoked"
    assert [c.code for c in list_certifications(store, status="revoked")] == ["CERT-1"]
    with pytest.raises(ValidationError):
        record_certification(
            store,
            actor=ACTOR,
            code="CERT-2",
            technician_id=tech.id,
            title="Bad dates",
            issued_on="2026-06-01",
            expires_on="2026-06-01",
        )


def test_training_records_and_summary(store: Store) -> None:
    tech = make_technician(store)
    record_training(
        store,
        actor=ACTOR,
        technician_id=tech.id,
        course="Uncertainty basics",
        completed_on="2026-02-01",
        hours=16.0,
        outcome="pass",
        provider="NMI",
    )
    record_training(
        store,
        actor=ACTOR,
        technician_id=tech.id,
        course="Safety refresher",
        completed_on="2026-03-01",
        hours=4.0,
        outcome="attended",
    )
    records = list_training(store, technician_id=tech.id)
    assert [r.course for r in records] == ["Safety refresher", "Uncertainty basics"]
    summary = {row.technician_code: row for row in training_summary(store)}
    assert summary[tech.code].courses == 2
    assert summary[tech.code].passed == 1
    assert summary[tech.code].total_hours == 20.0
    assert summary[tech.code].latest_on == "2026-03-01"
    recent = {row.technician_code: row for row in training_summary(store, since="2026-02-15")}
    assert recent[tech.code].courses == 1
    with pytest.raises(ValidationError):
        record_training(
            store,
            actor=ACTOR,
            technician_id=tech.id,
            course="X",
            completed_on="2026-01-01",
            outcome="distinction",
        )
