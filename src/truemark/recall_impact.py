"""Recall impact analysis: which work a finding makes suspect."""

from datetime import date
from typing import NamedTuple

from truemark.nonconformances import open_nonconformance
from truemark.recall import StandardFinding, get_finding
from truemark.records import from_row
from truemark.specs import Severity
from truemark.standards import get_standard
from truemark.store import Store
from truemark.traceability import descendant_ids
from truemark.validation import require_actor


class AffectedCertificate(NamedTuple):
    number: str
    issued_on: date
    result: str
    job_code: str
    instrument_code: str
    customer_code: str
    standard_code: str


class AffectedJob(NamedTuple):
    job_id: int
    job_code: str
    status: str
    completed_on: date | None
    customer_code: str
    standard_code: str
    certificate_number: str


class ImpactReport(NamedTuple):
    finding: StandardFinding
    standard_code: str
    window_start: date
    window_end: date
    certificates: tuple[AffectedCertificate, ...]
    jobs: tuple[AffectedJob, ...]
    customers: tuple[str, ...]


def impact(store: Store, finding_id: int) -> ImpactReport:
    """Certificates and jobs suspect because of a finding.

    The window runs from the standard's last calibration (the last
    moment it was known good) to the day the fault was found. Work
    supported by descendant standards is included, because their
    calibration inherited the fault. Open jobs are listed too: they
    must switch standards before completion.
    """
    finding = get_finding(store, finding_id)
    standard = get_standard(store, finding.standard_id)
    ids = descendant_ids(store, finding.standard_id)
    placeholders = ", ".join("?" for _ in ids)
    window = (standard.calibrated_on.isoformat(), finding.found_on.isoformat())
    job_joins = """
        JOIN instruments i ON i.id = j.instrument_id
        JOIN customers c ON c.id = i.customer_id
        JOIN reference_standards s ON s.id = j.standard_id
    """
    certificate_rows = store.query_all(
        f"""
        SELECT cert.number, cert.issued_on, cert.result, j.code AS job_code,
               i.code AS instrument_code, c.code AS customer_code,
               s.code AS standard_code
        FROM certificates cert
        JOIN calibration_jobs j ON j.id = cert.job_id
        {job_joins}
        WHERE j.standard_id IN ({placeholders})
          AND cert.issued_on >= ? AND cert.issued_on <= ?
        ORDER BY cert.issued_on, cert.number
        """,
        (*ids, *window),
    )
    job_rows = store.query_all(
        f"""
        SELECT j.id AS job_id, j.code AS job_code, j.status, j.completed_on,
               c.code AS customer_code, s.code AS standard_code,
               COALESCE(cert.number, '') AS certificate_number
        FROM calibration_jobs j
        {job_joins}
        LEFT JOIN certificates cert ON cert.job_id = j.id
        WHERE j.standard_id IN ({placeholders})
          AND j.status != 'cancelled'
          AND (j.completed_on IS NULL
               OR (j.completed_on >= ? AND j.completed_on <= ?))
        ORDER BY j.received_on, j.code
        """,
        (*ids, *window),
    )
    certificates = tuple(from_row(AffectedCertificate, row) for row in certificate_rows)
    jobs = tuple(from_row(AffectedJob, row) for row in job_rows)
    customers = tuple(
        sorted(
            {item.customer_code for item in certificates} | {item.customer_code for item in jobs}
        )
    )
    return ImpactReport(
        finding=finding,
        standard_code=standard.code,
        window_start=standard.calibrated_on,
        window_end=finding.found_on,
        certificates=certificates,
        jobs=jobs,
        customers=customers,
    )


class RaiseResult(NamedTuple):
    finding_id: int
    created: tuple[str, ...]
    skipped_existing: tuple[str, ...]


def raise_nonconformances(
    store: Store, *, actor: str, finding_id: int, severity: Severity = Severity.MAJOR
) -> RaiseResult:
    """Raise one nonconformance per affected completed job.

    Idempotent: a job that already has the recall nonconformance for
    this finding is skipped and reported, so re-running after new
    certificates surface only raises the new ones. Open jobs are not
    raised against — they can still switch standards — but they stay
    visible in the impact report.
    """
    actor = require_actor(actor)
    report = impact(store, finding_id)
    created: list[str] = []
    skipped: list[str] = []
    with store.transaction():
        for job in report.jobs:
            if job.status != "completed":
                continue
            code = f"RECALL-{report.finding.code}-{job.job_code}"
            existing = store.query_one("SELECT id FROM nonconformances WHERE code = ?", (code,))
            if existing is not None:
                skipped.append(code)
                continue
            open_nonconformance(
                store,
                actor=actor,
                job_id=job.job_id,
                code=code,
                severity=severity,
                description=(
                    f"Standard {report.standard_code} found out of tolerance "
                    f"(finding {report.finding.code}, deviation "
                    f"{report.finding.deviation}); certificate "
                    f"{job.certificate_number or 'not issued'} is suspect"
                ),
                opened_on=report.finding.found_on.isoformat(),
            )
            created.append(code)
        store.audit(
            actor=actor,
            action="standard.finding_raise",
            entity_type="standard",
            entity_id=report.finding.standard_id,
            detail=f"{report.finding.code}:created={len(created)}:skipped={len(skipped)}",
        )
    return RaiseResult(
        finding_id=finding_id, created=tuple(created), skipped_existing=tuple(skipped)
    )
