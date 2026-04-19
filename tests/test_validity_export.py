"""Bulk validity export: verdicts, horizons, buckets and CSV."""

import pytest

from helpers import ACTOR, make_completed_job
from truemark import validity_export as export
from truemark.certificates import issue_certificate
from truemark.certificates_amend import amend_certificate, void_certificate
from truemark.errors import ValidationError
from truemark.store import Store


def _certified(store: Store, job_code: str, number: str) -> int:
    job = make_completed_job(store, code=job_code)
    certificate = issue_certificate(
        store, actor=ACTOR, job_id=job.id, number=number, issued_on="2026-12-11"
    )
    return certificate.id


def _register(store: Store) -> None:
    """One current, one superseded pair and one void certificate."""
    _certified(store, "JOB-A", "CERT-A")
    original = _certified(store, "JOB-B", "CERT-B")
    amend_certificate(
        store,
        actor=ACTOR,
        certificate_id=original,
        number="CERT-B2",
        issued_on="2026-12-15",
        reason="address corrected",
    )
    voided = _certified(store, "JOB-C", "CERT-C")
    void_certificate(store, actor=ACTOR, certificate_id=voided, reason="issued in error")


def test_export_rows_carry_every_verdict(store: Store) -> None:
    _register(store)
    rows = export.export_rows(store, as_of="2027-01-15")
    by_number = {row.number: row for row in rows}
    assert set(by_number) == {"CERT-A", "CERT-B", "CERT-B2", "CERT-C"}
    assert by_number["CERT-A"].verdict == "in_force"
    assert by_number["CERT-B"].verdict == "superseded"
    assert by_number["CERT-B"].current_number == "CERT-B2"
    assert by_number["CERT-B2"].current_number == "CERT-B2"
    assert by_number["CERT-C"].verdict == "void"
    assert by_number["CERT-A"].result == "pass"
    assert by_number["CERT-A"].days_to_due > 300


def test_export_rows_filter_and_page(store: Store) -> None:
    _register(store)
    superseded = export.export_rows(store, as_of="2027-01-15", verdict="superseded")
    assert [row.number for row in superseded] == ["CERT-B"]
    first_page = export.export_rows(store, as_of="2027-01-15", limit=2)
    second_page = export.export_rows(store, as_of="2027-01-15", limit=2, offset=2)
    assert len(first_page) == 2 and len(second_page) == 2
    assert {row.number for row in first_page}.isdisjoint(row.number for row in second_page)
    with pytest.raises(ValidationError, match="verdict must be one of"):
        export.export_rows(store, as_of="2027-01-15", verdict="pending")
    with pytest.raises(ValidationError, match="limit must be between"):
        export.export_rows(store, as_of="2027-01-15", limit=0)


def test_past_due_verdict_after_due_date(store: Store) -> None:
    _register(store)
    rows = export.export_rows(store, as_of="2028-06-01", verdict="past_due")
    assert {row.number for row in rows} == {"CERT-A", "CERT-B2"}
    assert all(row.days_to_due < 0 for row in rows)
    summary = export.validity_summary(store, as_of="2028-06-01")
    assert (summary.total, summary.past_due, summary.in_force) == (4, 2, 0)
    assert (summary.superseded, summary.void) == (1, 1)
    assert summary.longest_past_due_days > 100
    assert summary.expiring_30_days == 0 and summary.expiring_90_days == 0


def test_expiring_soon_window_is_inclusive(store: Store) -> None:
    _certified(store, "JOB-A", "CERT-A")
    due = export.export_rows(store, as_of="2027-01-01")[0].next_due_on
    inside = export.expiring_soon(store, as_of="2027-01-01", within_days=400)
    assert [row.number for row in inside] == ["CERT-A"]
    assert inside[0].next_due_on == due
    assert export.expiring_soon(store, as_of="2027-01-01", within_days=30) == []
    after_due = export.expiring_soon(store, as_of="2028-06-01", within_days=400)
    assert after_due == []
    with pytest.raises(ValidationError, match="within_days"):
        export.expiring_soon(store, as_of="2027-01-01", within_days=0)


def test_due_buckets_report_every_band(store: Store) -> None:
    _register(store)
    buckets = export.due_buckets(store, as_of="2027-01-15")
    assert [bucket.bucket for bucket in buckets] == [
        "past_due",
        "due_0_30",
        "due_31_90",
        "due_91_180",
        "due_over_180",
    ]
    assert buckets[0].certificates == 0 and buckets[0].earliest_due_on is None
    assert buckets[-1].certificates == 2
    assert buckets[-1].earliest_due_on is not None
    later = export.due_buckets(store, as_of="2028-06-01")
    assert later[0].certificates == 2


def test_export_csv_is_ingestible_text(store: Store) -> None:
    _register(store)
    payload = export.export_csv(store, as_of="2027-01-15")
    lines = payload.csv_text.strip().splitlines()
    assert payload.row_count == 4 and payload.verdict == "all"
    assert lines[0] == (
        "number,verdict,days_to_due,result,issued_on,next_due_on,status,current_number"
    )
    assert any(line.startswith("CERT-B,superseded,") for line in lines)
    assert any(line.endswith(",CERT-B2") for line in lines)
    only_void = export.export_csv(store, as_of="2027-01-15", verdict="void")
    assert only_void.row_count == 1 and "CERT-C,void," in only_void.csv_text
    with pytest.raises(ValidationError, match="verdict must be one of"):
        export.export_csv(store, as_of="2027-01-15", verdict="lost")
