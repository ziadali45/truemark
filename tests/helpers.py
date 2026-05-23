"""Shared seeding through domain creators, never raw inserts."""

import json
import shlex
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from truemark.audit_findings import AuditFinding, raise_finding
from truemark.audits import InternalAudit, create_audit, start_audit
from truemark.billing import create_invoice, transition_invoice
from truemark.capacity import set_weekly_capacity
from truemark.cli import main
from truemark.competencies import Competency, record_competency
from truemark.contracts import ServiceContract, create_contract
from truemark.customers import create_customer
from truemark.documents import ControlledDocument, create_document
from truemark.instruments import create_instrument, get_instrument
from truemark.jobs import create_job, get_job
from truemark.jobs_lifecycle import transition_job
from truemark.measurements import add_point, record_reading
from truemark.nonconformances import open_nonconformance
from truemark.procedures import create_procedure
from truemark.proficiency import PtRound, create_round, open_round
from truemark.specs import (
    CalibrationJob,
    Customer,
    Instrument,
    Invoice,
    InvoiceStatus,
    JobStatus,
    MeasurementPoint,
    Nonconformance,
    Procedure,
    ReferenceStandard,
    Severity,
    Technician,
)
from truemark.standards import create_standard
from truemark.store import Store
from truemark.technicians import create_technician

ACTOR = "alice"


def make_customer(store: Store, code: str = "ACME") -> Customer:
    return create_customer(
        store, actor=ACTOR, code=code, name=f"{code} Manufacturing", email="lab@example.com"
    )


def make_technician(store: Store, code: str = "T01", level: int = 3) -> Technician:
    return create_technician(
        store, actor=ACTOR, code=code, name="Sam Rivera", competency_level=level
    )


def make_standard(
    store: Store, code: str = "STD-1", expires: str = "2027-06-30"
) -> ReferenceStandard:
    return create_standard(
        store,
        actor=ACTOR,
        code=code,
        name="Gauge block set",
        serial="GB-100",
        traceability_ref="NMI-CERT-2026-441",
        calibrated_on="2026-07-01",
        expires_on=expires,
        uncertainty="0.002",
        unit="mm",
    )


def make_instrument(
    store: Store, customer_id: int, code: str = "CAL-1", instrument_type: str = "caliper"
) -> Instrument:
    return create_instrument(
        store,
        actor=ACTOR,
        customer_id=customer_id,
        code=code,
        instrument_type=instrument_type,
        description="Digital caliper",
        serial=f"SN-{code}",
        interval_months=12,
        manufacturer="Acme Instruments",
        model="CD-6",
        last_calibrated_on="2026-01-31",
    )


def make_procedure(store: Store, code: str = "PROC-CAL", level: int = 3) -> Procedure:
    """The caliper procedure most budget and checklist tests build on.

    One shared factory replaces the identical local copies the
    procedure and budget test modules each carried; ``level`` is
    the required competency the procedure demands of its operator.
    """
    return create_procedure(
        store,
        actor=ACTOR,
        code=code,
        name="Caliper calibration",
        instrument_type="caliper",
        required_competency=level,
    )


def seeded_instrument(store: Store, code: str = "CAL-1") -> Instrument:
    """One customer with one instrument, for tests needing only the latter."""
    return make_instrument(store, make_customer(store).id, code=code)


def make_audit(
    store: Store,
    code: str = "IA-1",
    planned_on: str = "2026-12-01",
    branch_id: int | None = None,
    *,
    started: bool = False,
) -> InternalAudit:
    """One QMS audit led by qm, optionally already started."""
    audit = create_audit(
        store,
        actor=ACTOR,
        code=code,
        title=f"Audit {code}",
        scope="QMS",
        lead_auditor="qm",
        planned_on=planned_on,
        branch_id=branch_id,
    )
    if started:
        return start_audit(store, actor=ACTOR, audit_id=audit.id, started_on=planned_on)
    return audit


def make_finding(
    store: Store,
    audit_id: int,
    code: str = "F-1",
    severity: str = "minor",
    raised_on: str = "2026-12-03",
    clause: str = "",
) -> AuditFinding:
    return raise_finding(
        store,
        actor=ACTOR,
        audit_id=audit_id,
        code=code,
        severity=severity,
        description=f"Finding {code}",
        raised_on=raised_on,
        clause=clause,
    )


def make_contract(store: Store, customer_id: int, code: str = "CON-1") -> ServiceContract:
    return create_contract(
        store,
        actor=ACTOR,
        code=code,
        customer_id=customer_id,
        title="Annual cover",
        starts_on="2026-01-01",
        ends_on="2027-12-31",
    )


def make_job(
    store: Store,
    code: str = "JOB-1",
    standard: ReferenceStandard | None = None,
    price_cents: int = 15000,
) -> CalibrationJob:
    customer = make_customer(store, code=f"CUST-{code}")
    instrument = make_instrument(store, customer.id, code=f"INST-{code}")
    technician = make_technician(store, code=f"TECH-{code}")
    standard = standard or make_standard(store, code=f"STD-{code}")
    return create_job(
        store,
        actor=ACTOR,
        code=code,
        instrument_id=instrument.id,
        received_on="2026-12-01",
        technician_id=technician.id,
        standard_id=standard.id,
        promised_on="2026-12-15",
        price_cents=price_cents,
    )


def make_imbalanced_lab(store: Store) -> tuple[int, int, list[int]]:
    """T-A loaded with three 60-minute jobs, T-B idle, capacities set."""
    customer = make_customer(store)
    instrument = make_instrument(store, customer.id)
    loaded = make_technician(store, code="T-A")
    idle = make_technician(store, code="T-B")
    set_weekly_capacity(store, actor=ACTOR, technician_id=loaded.id, weekly_capacity_minutes=120)
    job_ids = []
    for index, promised in enumerate(("2026-12-20", "2026-12-22", "2026-12-24")):
        job = create_job(
            store,
            actor=ACTOR,
            code=f"JOB-{index}",
            instrument_id=instrument.id,
            received_on="2026-12-18",
            technician_id=loaded.id,
            promised_on=promised,
        )
        job_ids.append(job.id)
    return loaded.id, idle.id, job_ids


def make_point(
    store: Store,
    job_id: int,
    *,
    label: str = "P1",
    nominal: str = "10",
    tolerance_plus: str = "0.5",
    uncertainty: str = "0.1",
) -> MeasurementPoint:
    return add_point(
        store,
        actor=ACTOR,
        job_id=job_id,
        label=label,
        nominal=nominal,
        unit="mm",
        tolerance_plus=tolerance_plus,
        tolerance_minus="0.5",
        uncertainty=uncertainty,
    )


def make_nonconformance(
    store: Store,
    job_id: int,
    *,
    code: str = "NC-1",
    severity: Severity = Severity.MINOR,
    description: str = "Label smudged",
    opened_on: str = "2026-12-03",
) -> Nonconformance:
    return open_nonconformance(
        store,
        actor=ACTOR,
        job_id=job_id,
        code=code,
        severity=severity,
        description=description,
        opened_on=opened_on,
    )


def complete_job(store: Store, job_id: int, on: date = date(2026, 12, 10)) -> CalibrationJob:
    """Walk a job through its states to completed on a date."""
    for target in (JobStatus.SCHEDULED, JobStatus.IN_PROGRESS, JobStatus.AWAITING_REVIEW):
        transition_job(store, actor=ACTOR, job_id=job_id, target=target)
    return transition_job(store, actor=ACTOR, job_id=job_id, target=JobStatus.COMPLETED, on=on)


def make_completed_job(store: Store, code: str = "JOB-1", as_left: str = "10.1") -> CalibrationJob:
    """A completed job with one measured point (nominal 10, tolerance 0.5)."""
    job = make_job(store, code=code)
    point = make_point(store, job.id)
    record_reading(store, actor=ACTOR, point_id=point.id, phase="as_found", value="10.9")
    record_reading(store, actor=ACTOR, point_id=point.id, phase="as_left", value=as_left)
    return complete_job(store, job.id)


def job_customer_id(store: Store, job_id: int) -> int:
    """The customer owning a job's instrument, for billing seeds."""
    return get_instrument(store, get_job(store, job_id).instrument_id).customer_id


def make_invoice(
    store: Store,
    job_id: int,
    number: str = "INV-1",
    customer_id: int | None = None,
    currency: str = "EGP",
) -> Invoice:
    """Draft invoice for one job, billed to its own customer unless stated."""
    owner = job_customer_id(store, job_id) if customer_id is None else customer_id
    return create_invoice(
        store, actor=ACTOR, customer_id=owner, number=number, job_ids=[job_id], currency=currency
    )


def issue_invoice(store: Store, invoice_id: int, on: str = "2026-12-12") -> Invoice:
    """Issue one draft invoice on a stated date; the shared seed step."""
    return transition_invoice(
        store, actor=ACTOR, invoice_id=invoice_id, target=InvoiceStatus.ISSUED, on=on
    )


def make_issued_invoice(
    store: Store,
    *,
    job_code: str = "JOB-1",
    number: str = "INV-1",
    issued_on: str = "2026-12-12",
) -> int:
    """A completed job billed and issued; returns the invoice id (15000 cents)."""
    job = make_completed_job(store, code=job_code)
    invoice = make_invoice(store, job.id, number=number)
    issue_invoice(store, invoice.id, on=issued_on)
    return invoice.id


def make_competency(
    store: Store,
    technician_id: int,
    instrument_type: str = "caliper",
    level: int = 3,
    assessed_on: str = "2026-01-01",
    expires_on: str = "2027-01-01",
    assessor: str = "qa-lead",
) -> Competency:
    """One competency assessment; defaults are the caliper level-3 record."""
    return record_competency(
        store,
        actor=ACTOR,
        technician_id=technician_id,
        instrument_type=instrument_type,
        level=level,
        assessed_on=assessed_on,
        expires_on=expires_on,
        assessor=assessor,
    )


def make_document(
    store: Store, code: str = "SOP-CAL-01", title: str = "Caliper SOP"
) -> ControlledDocument:
    """The controlled procedure document document tests build revisions on."""
    return create_document(
        store,
        actor=ACTOR,
        code=code,
        title=title,
        kind="procedure",
        owner="quality-manager",
        created_on="2026-01-15",
        review_interval_months=12,
    )


def make_pt_round(store: Store, code: str = "PT-2026-1", opened_on: str = "2026-11-01") -> PtRound:
    """An open PT round: assigned 100.00 g, sigma_pt 0.15."""
    pt_round = create_round(
        store,
        actor=ACTOR,
        code=code,
        title="Mass comparison",
        measurand="mass",
        unit="g",
        assigned_value="100.00",
        assigned_uncertainty="0.04",
        sigma_pt="0.15",
        provider="National PT provider",
    )
    return open_round(store, actor=ACTOR, round_id=pt_round.id, opened_on=opened_on)


def run_cli(db: Path, *argv: str) -> int:
    """Invoke the real CLI entry point against a file database."""
    return main(["--db", str(db), *argv])


def run_command(db: Path, capsys: pytest.CaptureFixture[str], command: str) -> tuple[int, str]:
    """Run one CLI command line, returning exit code and stdout."""
    code = main(["--db", str(db), *shlex.split(command)])
    return code, capsys.readouterr().out


def command_json(db: Path, capsys: pytest.CaptureFixture[str], command: str) -> Any:
    """Run one command line with --json, expecting success, and parse it."""
    code, out = run_command(db, capsys, command + " --json")
    assert code == 0, out
    return json.loads(out)


def captured_json(capsys: pytest.CaptureFixture[str]) -> Any:
    """Parse the JSON document the CLI just printed to stdout."""
    return json.loads(capsys.readouterr().out)


def drain(capsys: pytest.CaptureFixture[str]) -> None:
    """Discard CLI output printed by setup steps."""
    capsys.readouterr()


def quiet(capsys: pytest.CaptureFixture[str], code: int) -> int:
    """Discard output from a setup call and return its exit code."""
    drain(capsys)
    return code


def cli_json(db: Path, capsys: pytest.CaptureFixture[str], *argv: str) -> Any:
    """Run one CLI command expecting success and parse its JSON output."""
    assert run_cli(db, *argv, "--json") == 0
    return captured_json(capsys)


def cli_exit(db: Path, capsys: pytest.CaptureFixture[str], *argv: str) -> int:
    """Run one CLI command, discard its output, and return its exit code."""
    code = run_cli(db, *argv)
    drain(capsys)
    return code


def create_standard_cli(
    db: Path,
    *,
    name: str = "Gauge blocks",
    serial: str = "GB-1",
    traceability: str = "NMI-1",
    calibrated_on: str = "2026-07-01",
    expires_on: str = "2027-06-30",
    uncertainty: str = "0.002",
    extra: tuple[str, ...] = (),
) -> int:
    return run_cli(
        db,
        "standard",
        "create",
        "--actor",
        "alice",
        "--code",
        "STD-1",
        "--name",
        name,
        "--serial",
        serial,
        "--traceability",
        traceability,
        "--calibrated-on",
        calibrated_on,
        "--expires-on",
        expires_on,
        "--uncertainty",
        uncertainty,
        "--unit",
        "mm",
        *extra,
    )


def create_customer_cli(
    db: Path, *, code: str = "ACME", name: str = "Acme", extra: tuple[str, ...] = ()
) -> int:
    return run_cli(
        db, "customer", "create", "--actor", "alice", "--code", code, "--name", name, *extra
    )


def create_instrument_cli(
    db: Path,
    *,
    code: str = "CAL-1",
    description: str = "Caliper",
    serial: str = "SN-1",
    instrument_type: str = "caliper",
    extra: tuple[str, ...] = (),
) -> int:
    return run_cli(
        db,
        "instrument",
        "create",
        "--actor",
        "alice",
        "--customer",
        "1",
        "--code",
        code,
        "--description",
        description,
        "--serial",
        serial,
        "--interval-months",
        "12",
        "--type",
        instrument_type,
        *extra,
    )


def technician_create_args(*, level: str = "3") -> tuple[str, ...]:
    """The one technician-create argv, shared by seeding and CLI tests."""
    return (
        "technician",
        "create",
        "--actor",
        "alice",
        "--code",
        "T01",
        "--name",
        "Sam Rivera",
        "--level",
        level,
    )


def point_args() -> tuple[str, ...]:
    """The one measurement-point argv tail (label P1, 10 mm, ±0.5)."""
    return (
        "--label",
        "P1",
        "--nominal",
        "10",
        "--unit",
        "mm",
        "--tolerance-plus",
        "0.5",
        "--tolerance-minus",
        "0.5",
        "--uncertainty",
        "0.1",
    )


def seed_lab_cli(db: Path) -> None:
    """One customer, technician, standard and instrument, ids all 1."""
    run_cli(db, "init")
    create_customer_cli(db)
    run_cli(db, *technician_create_args())
    create_standard_cli(db)
    create_instrument_cli(db)


def create_contract_cli(db: Path, *, code: str = "CON-1") -> int:
    argv = ["contract", "create", "--actor", "alice", "--code", code, "--customer", "1"]
    argv += ["--title", "Cover", "--starts-on", "2026-01-01", "--ends-on", "2027-12-31"]
    return run_cli(db, *argv)


def create_lab_cli(db: Path, capsys: pytest.CaptureFixture[str], code: str = "EXT-CLI") -> Any:
    argv = ["subcontract", "add-lab", "--actor", "alice", "--code", code]
    argv += ["--name", "External CLI Lab"]
    return cli_json(db, capsys, *argv)


def create_procedure_cli(db: Path, *, extra: tuple[str, ...] = ()) -> int:
    return run_cli(
        db,
        "procedure",
        "create",
        "--actor",
        "alice",
        "--code",
        "PROC-CAL",
        "--name",
        "Caliper calibration",
        "--type",
        "caliper",
        "--required-level",
        "3",
        *extra,
    )


def job_create_args(
    *,
    assigned: bool = True,
    code: str = "JOB-1",
    price: str | None = None,
    extra: tuple[str, ...] = (),
) -> tuple[str, ...]:
    """The one job-create argv; tests needing the payload reuse it too."""
    argv = [
        "job",
        "create",
        "--actor",
        "alice",
        "--code",
        code,
        "--instrument",
        "1",
        "--received-on",
        "2026-12-01",
    ]
    if assigned:
        argv += ["--technician", "1", "--standard", "1"]
    if price is not None:
        argv += ["--price", price]
    return (*argv, *extra)


def create_job_cli(
    db: Path, *, assigned: bool = True, code: str = "JOB-1", price: str | None = None
) -> int:
    return run_cli(db, *job_create_args(assigned=assigned, code=code, price=price))


def add_point_cli(db: Path, *, extra: tuple[str, ...] = ()) -> int:
    return run_cli(
        db, "measurement", "add", "--actor", "alice", "--job", "1", *point_args(), *extra
    )


def record_cli(db: Path, phase: str, value: str, *, extra: tuple[str, ...] = ()) -> int:
    return run_cli(
        db,
        "measurement",
        "record",
        "1",
        "--actor",
        "alice",
        "--phase",
        phase,
        "--value",
        value,
        *extra,
    )


def make_borderline_job(store: Store) -> int:
    """Domain-seeded twin of seed_borderline_cli; returns the job id."""
    job = make_job(store)
    point = make_point(store, job.id)
    record_reading(store, actor=ACTOR, point_id=point.id, phase="as_found", value="10.9")
    record_reading(store, actor=ACTOR, point_id=point.id, phase="as_left", value="10.43")
    return job.id


def seed_borderline_cli(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Job 1 with point P1 reading 10.43 as-left: guard-band borderline."""
    quiet(capsys, create_job_cli(db))
    quiet(capsys, add_point_cli(db))
    quiet(capsys, record_cli(db, "as_found", "10.9"))
    quiet(capsys, record_cli(db, "as_left", "10.43"))


def create_invoice_cli(db: Path, *, extra: tuple[str, ...] = ()) -> int:
    return run_cli(
        db,
        "invoice",
        "create",
        "--actor",
        "alice",
        "--customer",
        "1",
        "--number",
        "INV-1",
        "--jobs",
        "1",
        *extra,
    )


def issue_certificate_cli(db: Path, *, extra: tuple[str, ...] = ()) -> int:
    return run_cli(
        db,
        "certificate",
        "issue",
        "--actor",
        "alice",
        "--job",
        "1",
        "--number",
        "CERT-1",
        "--issued-on",
        "2026-12-11",
        *extra,
    )
