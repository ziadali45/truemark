"""Notification generation, idempotency, export and acknowledgement."""

import json

import pytest

from helpers import ACTOR, make_instrument, make_job
from truemark.certificates import issue_certificate
from truemark.errors import BlockedError, InvalidTransitionError, ValidationError
from truemark.notifications import list_notices
from truemark.notifications_admin import acknowledge_notice, batch_counts
from truemark.notifications_export import export_batch
from truemark.notifications_generate import (
    generate_certificate_ready,
    generate_due_reminders,
    generate_overdue_digest,
)
from truemark.specs import CalibrationJob, Customer
from truemark.store import Store


def test_due_reminders_are_idempotent(store: Store, customer: Customer) -> None:
    make_instrument(store, customer.id)
    first = generate_due_reminders(
        store, actor=ACTOR, code="DUE-1", as_of="2027-01-15", within_days=30
    )
    assert first.queued == 1
    assert first.skipped_duplicates == 0
    notices = list_notices(store, first.batch_id)
    assert notices[0].recipient == "lab@example.com"
    assert "CAL-1" in notices[0].subject
    assert notices[0].entity_type == "instrument"
    second = generate_due_reminders(
        store, actor=ACTOR, code="DUE-2", as_of="2027-01-15", within_days=30
    )
    assert second.queued == 0
    assert second.skipped_duplicates == 1
    assert batch_counts(store, first.batch_id) == {
        "queued": 1,
        "exported": 0,
        "acknowledged": 0,
        "total": 1,
    }


def test_certificate_ready_and_export_formats(store: Store, completed_job: CalibrationJob) -> None:
    issue_certificate(
        store, actor=ACTOR, job_id=completed_job.id, number="CERT-77", issued_on="2026-12-11"
    )
    result = generate_certificate_ready(
        store, actor=ACTOR, code="READY-1", as_of="2026-12-15", since_days=7
    )
    assert result.queued == 1
    rendered = export_batch(
        store, actor=ACTOR, batch_id=result.batch_id, format="json", exported_on="2026-12-15"
    )
    payload = json.loads(rendered)
    assert payload["batch"] == "READY-1"
    assert payload["kind"] == "certificate_ready"
    assert payload["notices"][0]["subject"].startswith("Certificate CERT-77 ready")
    assert batch_counts(store, result.batch_id)["exported"] == 1
    with pytest.raises(InvalidTransitionError, match="is exported, not generated"):
        export_batch(
            store, actor=ACTOR, batch_id=result.batch_id, format="json", exported_on="2026-12-16"
        )
    again = generate_certificate_ready(
        store, actor=ACTOR, code="READY-2", as_of="2026-12-15", since_days=7
    )
    assert again.queued == 0
    assert again.skipped_duplicates == 1


def test_overdue_digest_groups_by_customer(store: Store) -> None:
    make_job(store, code="JOB-LATE")
    result = generate_overdue_digest(store, actor=ACTOR, code="DIGEST-1", as_of="2027-01-20")
    assert result.queued == 1
    notice = list_notices(store, result.batch_id)[0]
    assert notice.recipient == "CUST-JOB-LATE"
    assert "JOB-LATE" in notice.body
    assert "days overdue" in notice.body
    text = export_batch(
        store, actor=ACTOR, batch_id=result.batch_id, format="text", exported_on="2027-01-20"
    )
    assert text.startswith("Notification batch DIGEST-1 (overdue_digest): 1 notice(s)")
    assert "To: CUST-JOB-LATE" in text
    acked = acknowledge_notice(
        store, actor=ACTOR, notice_id=notice.id, acknowledged_on="2027-01-21"
    )
    assert acked.status == "acknowledged"
    with pytest.raises(BlockedError, match="already acknowledged"):
        acknowledge_notice(store, actor=ACTOR, notice_id=notice.id, acknowledged_on="2027-01-22")


def test_export_csv_and_validation(store: Store, customer: Customer) -> None:
    make_instrument(store, customer.id)
    result = generate_due_reminders(store, actor=ACTOR, code="DUE-CSV", as_of="2027-01-15")
    rendered = export_batch(
        store, actor=ACTOR, batch_id=result.batch_id, format="csv", exported_on="2027-01-15"
    )
    lines = rendered.splitlines()
    assert lines[0] == "batch,recipient,subject,body,entity_type,entity_id"
    assert lines[1].startswith("DUE-CSV,lab@example.com,")
    with pytest.raises(ValidationError, match="format must be one of"):
        export_batch(
            store, actor=ACTOR, batch_id=result.batch_id, format="pdf", exported_on="2027-01-15"
        )
