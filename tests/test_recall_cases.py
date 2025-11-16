"""Recall cases: opening from impact, party follow-up, closure."""

from datetime import date

import pytest

from helpers import ACTOR, complete_job, make_job, make_point, make_standard
from truemark.certificates import issue_certificate
from truemark.errors import BlockedError, ConflictError, NotFoundError, ValidationError
from truemark.measurements import record_reading
from truemark.recall import record_finding
from truemark.recall_cases import add_party, get_case, list_cases, list_parties, open_case
from truemark.recall_closure import case_progress
from truemark.recall_workflow import acknowledge_party, notify_party, record_return
from truemark.specs import ReferenceStandard
from truemark.store import Store


def _completed(store: Store, code: str, standard: ReferenceStandard, value: str) -> int:
    job = make_job(store, code=code, standard=standard)
    point = make_point(store, job.id)
    record_reading(store, actor=ACTOR, point_id=point.id, phase="as_found", value="10.9")
    record_reading(store, actor=ACTOR, point_id=point.id, phase="as_left", value=value)
    complete_job(store, job.id)
    return job.id


def _finding_with_case(store: Store) -> tuple[int, int]:
    """One certificated job and one completed uncertificated job, same standard."""
    standard = make_standard(store)
    first_id = _completed(store, "JOB-A", standard, "10.1")
    issue_certificate(store, actor=ACTOR, job_id=first_id, number="CERT-A", issued_on="2026-12-11")
    _completed(store, "JOB-B", standard, "10.2")
    finding = record_finding(
        store,
        actor=ACTOR,
        code="FIND-R",
        standard_id=standard.id,
        found_on="2026-12-20",
        deviation="0.02",
        description="Found high",
    )
    case = open_case(
        store,
        actor=ACTOR,
        code="RECALL-1",
        finding_id=finding.id,
        opened_on="2026-12-21",
        due_on="2027-01-20",
    )
    return finding.id, case.id


def test_open_case_snapshots_affected_parties(store: Store) -> None:
    finding_id, case_id = _finding_with_case(store)
    case = get_case(store, case_id)
    assert case.status == "open" and case.finding_id == finding_id
    parties = list_parties(store, case_id)
    assert [(p.job_code, p.certificate_number) for p in parties] == [
        ("JOB-A", "CERT-A"),
        ("JOB-B", ""),
    ]
    assert all(p.instrument_code for p in parties)
    assert [c.code for c in list_cases(store, status="open")] == ["RECALL-1"]
    assert list_cases(store, status="closed") == []
    progress = case_progress(store, case_id)
    assert (progress.parties, progress.notified, progress.outstanding) == (2, 0, 2)
    audit = store.list_audit(entity_type="recall_case", entity_id=case_id)
    assert audit[0].action == "recall_case.open"


def test_open_case_refusals(store: Store) -> None:
    finding_id, _case_id = _finding_with_case(store)
    with pytest.raises(ConflictError, match="already has open recall"):
        open_case(
            store,
            actor=ACTOR,
            code="RECALL-2",
            finding_id=finding_id,
            opened_on="2026-12-22",
            due_on="2027-01-20",
        )
    with pytest.raises(BlockedError, match="due_on"):
        open_case(
            store,
            actor=ACTOR,
            code="RECALL-3",
            finding_id=finding_id,
            opened_on="2026-12-22",
            due_on="2026-12-01",
        )
    with pytest.raises(BlockedError, match="before finding"):
        open_case(
            store,
            actor=ACTOR,
            code="RECALL-4",
            finding_id=finding_id,
            opened_on="2026-12-19",
            due_on="2027-01-20",
        )
    lonely = make_standard(store, code="STD-LONELY")
    finding = record_finding(
        store,
        actor=ACTOR,
        code="FIND-L",
        standard_id=lonely.id,
        found_on="2026-12-20",
        deviation="0.01",
        description="No work supported",
    )
    with pytest.raises(BlockedError, match="nothing to recall"):
        open_case(
            store,
            actor=ACTOR,
            code="RECALL-5",
            finding_id=finding.id,
            opened_on="2026-12-21",
            due_on="2027-01-20",
        )
    with pytest.raises(NotFoundError, match="recall case not found"):
        get_case(store, 999)
    with pytest.raises(ValidationError, match="unknown recall case status"):
        list_cases(store, status="pending")


def test_add_party_for_newly_surfaced_certificate(store: Store) -> None:
    _finding_id, case_id = _finding_with_case(store)
    party = add_party(
        store,
        actor=ACTOR,
        case_id=case_id,
        customer_code="ACME",
        instrument_code="CAL-9",
        job_code="JOB-9",
        certificate_number="CERT-9",
        note="Surfaced by descendant-standard review",
    )
    assert party.return_status == "pending" and not party.resolved
    assert "descendant-standard" in party.disposition_note
    assert len(list_parties(store, case_id)) == 3
    assert case_progress(store, case_id).outstanding == 3
    with pytest.raises(ConflictError, match="already a party"):
        add_party(
            store,
            actor=ACTOR,
            case_id=case_id,
            customer_code="ACME",
            instrument_code="CAL-9",
            job_code="JOB-9",
            certificate_number="CERT-9",
            note="duplicate",
        )
    with pytest.raises(ValidationError, match="note"):
        add_party(
            store,
            actor=ACTOR,
            case_id=case_id,
            customer_code="ACME",
            instrument_code="CAL-10",
            job_code="JOB-10",
            note="  ",
        )
    audit = store.list_audit(entity_type="recall_case", entity_id=case_id)
    assert "recall_party.add" in [entry.action for entry in audit]


def test_party_sequence_is_enforced(store: Store) -> None:
    _finding_id, case_id = _finding_with_case(store)
    party = list_parties(store, case_id)[0]
    with pytest.raises(BlockedError, match="not been notified"):
        acknowledge_party(
            store,
            actor=ACTOR,
            party_id=party.id,
            acknowledged_on="2026-12-22",
            acknowledged_by="qa@acme",
        )
    with pytest.raises(ValidationError, match="channel"):
        notify_party(store, actor=ACTOR, party_id=party.id, notified_on="2026-12-22", channel="fax")
    with pytest.raises(ValidationError, match="before case opened_on"):
        notify_party(
            store, actor=ACTOR, party_id=party.id, notified_on="2026-12-20", channel="email"
        )
    notified = notify_party(
        store, actor=ACTOR, party_id=party.id, notified_on="2026-12-22", channel="email"
    )
    assert notified.channel == "email" and notified.notified_by == ACTOR
    with pytest.raises(ConflictError, match="already notified"):
        notify_party(
            store, actor=ACTOR, party_id=party.id, notified_on="2026-12-23", channel="phone"
        )
    with pytest.raises(BlockedError, match="not acknowledged"):
        record_return(store, actor=ACTOR, party_id=party.id, status="returned", on="2026-12-24")
    with pytest.raises(ValidationError, match="before notified_on"):
        acknowledge_party(
            store,
            actor=ACTOR,
            party_id=party.id,
            acknowledged_on="2026-12-21",
            acknowledged_by="qa@acme",
        )
    acked = acknowledge_party(
        store,
        actor=ACTOR,
        party_id=party.id,
        acknowledged_on="2026-12-23",
        acknowledged_by="qa@acme",
    )
    assert acked.acknowledged_by == "qa@acme"
    with pytest.raises(ConflictError, match="already acknowledged"):
        acknowledge_party(
            store,
            actor=ACTOR,
            party_id=party.id,
            acknowledged_on="2026-12-24",
            acknowledged_by="qa@acme",
        )
    with pytest.raises(BlockedError, match="returned before recalibration"):
        record_return(store, actor=ACTOR, party_id=party.id, status="recalibrated", on="2026-12-24")
    returned = record_return(
        store, actor=ACTOR, party_id=party.id, status="returned", on="2026-12-27"
    )
    assert returned.return_status == "returned" and not returned.resolved
    with pytest.raises(ValidationError, match="before returned_on"):
        record_return(store, actor=ACTOR, party_id=party.id, status="recalibrated", on="2026-12-26")
    done = record_return(
        store,
        actor=ACTOR,
        party_id=party.id,
        status="recalibrated",
        on="2027-01-05",
        note="Recalibrated on STD-9",
    )
    assert done.resolved and done.recalibrated_on == date(2027, 1, 5)
    with pytest.raises(ConflictError, match="already recalibrated"):
        record_return(
            store,
            actor=ACTOR,
            party_id=party.id,
            status="waived",
            on="2027-01-06",
            note="late waiver",
        )
