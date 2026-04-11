"""Recall closure criteria and the overdue report."""

from datetime import date

import pytest

from helpers import ACTOR, make_completed_job
from test_recall_cases import _acknowledge, _finding, _finding_with_case, _open
from truemark.certificates import issue_certificate
from truemark.errors import BlockedError, ConflictError, ValidationError
from truemark.recall_cases import RecallCase, list_parties
from truemark.recall_closure import case_progress, close_case, customer_summary, overdue_cases
from truemark.recall_workflow import notify_party, record_return
from truemark.store import Store


def _close(store: Store, case_id: int, on: str, resolution: str) -> RecallCase:
    return close_case(store, actor=ACTOR, case_id=case_id, closed_on=on, resolution=resolution)


def _return(store: Store, party_id: int, status: str, note: str) -> None:
    record_return(store, actor=ACTOR, party_id=party_id, status=status, on="2026-12-28", note=note)


def test_waiver_needs_note_and_closure_criteria(store: Store) -> None:
    _finding_id, case_id = _finding_with_case(store)
    first, second = list_parties(store, case_id)
    with pytest.raises(BlockedError, match="2 unresolved"):
        _close(store, case_id, "2027-01-10", "done")
    for party in (first, second):
        notify_party(
            store, actor=ACTOR, party_id=party.id, notified_on="2026-12-22", channel="letter"
        )
        _acknowledge(store, party.id, "2026-12-24")
    with pytest.raises(ValidationError, match="note is required"):
        record_return(store, actor=ACTOR, party_id=first.id, status="waived", on="2026-12-28")
    _return(store, first.id, "waived", "Deviation inside customer tolerance")
    _return(store, second.id, "not_required", "No certificate issued")
    progress = case_progress(store, case_id)
    assert (progress.notified, progress.acknowledged, progress.resolved) == (2, 2, 2)
    closed = _close(store, case_id, "2027-01-10", "All parties dispositioned")
    assert closed.status == "closed" and closed.closed_by == ACTOR
    with pytest.raises(ConflictError, match="already closed"):
        _close(store, case_id, "2027-01-11", "again")
    with pytest.raises(ConflictError, match="is closed"):
        notify_party(
            store, actor=ACTOR, party_id=first.id, notified_on="2027-01-12", channel="email"
        )


def test_overdue_cases_report(store: Store) -> None:
    _finding_id, case_id = _finding_with_case(store)
    assert overdue_cases(store, as_of=date(2027, 1, 20)) == []
    overdue = overdue_cases(store, as_of=date(2027, 1, 25))
    assert len(overdue) == 1
    assert overdue[0].case_code == "RECALL-1"
    assert overdue[0].days_overdue == 5
    assert (overdue[0].parties, overdue[0].outstanding, overdue[0].unnotified) == (2, 2, 2)
    party = list_parties(store, case_id)[0]
    notify_party(store, actor=ACTOR, party_id=party.id, notified_on="2027-01-22", channel="portal")
    assert overdue_cases(store, as_of=date(2027, 1, 25))[0].unnotified == 1


def test_customer_summary_counts_open_exposure(store: Store) -> None:
    _finding_id, case_id = _finding_with_case(store)
    summary = customer_summary(store)
    assert [(s.customer_code, s.open_cases, s.parties) for s in summary] == [
        ("CUST-JOB-A", 1, 1),
        ("CUST-JOB-B", 1, 1),
    ]
    assert all(s.outstanding == 1 and s.unnotified == 1 for s in summary)
    party = list_parties(store, case_id)[0]
    notify_party(store, actor=ACTOR, party_id=party.id, notified_on="2026-12-22", channel="email")
    refreshed = {s.customer_code: s for s in customer_summary(store)}
    assert refreshed["CUST-JOB-A"].unnotified == 0
    assert refreshed["CUST-JOB-A"].outstanding == 1


def test_completed_job_helper_still_recalls(store: Store) -> None:
    job = make_completed_job(store)
    issue_certificate(store, actor=ACTOR, job_id=job.id, number="CERT-9", issued_on="2026-12-11")
    finding = _finding(store, "FIND-10", int(job.standard_id or 0), "0.03", "Found high on job")
    case = _open(store, "RECALL-9", finding.id, "2026-12-21", "2027-02-01")
    assert [p.certificate_number for p in list_parties(store, case.id)] == ["CERT-9"]
