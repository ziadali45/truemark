"""Declarations: entity shapes and enumerations shared across layers.

These immutable records are the vocabulary of the domain. Persistence
maps rows to them; the CLI renders them; neither invents its own field
names.
"""

from datetime import date
from decimal import Decimal
from enum import Enum
from typing import NamedTuple


class JobStatus(str, Enum):
    RECEIVED = "received"
    SCHEDULED = "scheduled"
    IN_PROGRESS = "in_progress"
    ON_HOLD = "on_hold"
    AWAITING_REVIEW = "awaiting_review"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


class Decision(str, Enum):
    PASS = "pass"
    FAIL = "fail"
    INDETERMINATE = "indeterminate"


class Severity(str, Enum):
    MINOR = "minor"
    MAJOR = "major"
    CRITICAL = "critical"


class NonconformanceStatus(str, Enum):
    OPEN = "open"
    CLOSED = "closed"


class InvoiceStatus(str, Enum):
    DRAFT = "draft"
    ISSUED = "issued"
    PAID = "paid"
    VOID = "void"


class InstrumentStatus(str, Enum):
    ACTIVE = "active"
    RETIRED = "retired"


class Customer(NamedTuple):
    id: int
    code: str
    name: str
    email: str
    active: bool
    address: str = ""
    credit_limit_cents: int | None = None
    payment_terms_days: int = 30


class Technician(NamedTuple):
    id: int
    code: str
    name: str
    email: str
    competency_level: int
    active: bool
    weekly_capacity_minutes: int = 2400


class ReferenceStandard(NamedTuple):
    id: int
    code: str
    name: str
    serial: str
    traceability_ref: str
    calibrated_on: date
    expires_on: date
    uncertainty: Decimal
    unit: str
    active: bool
    parent_standard_id: int | None = None

    def is_expired_on(self, day: date) -> bool:
        return day > self.expires_on


class Instrument(NamedTuple):
    id: int
    customer_id: int
    code: str
    instrument_type: str
    description: str
    manufacturer: str
    model: str
    serial: str
    interval_months: int
    last_calibrated_on: date | None
    next_due_on: date | None
    status: InstrumentStatus


class CalibrationJob(NamedTuple):
    id: int
    code: str
    instrument_id: int
    technician_id: int | None
    standard_id: int | None
    status: JobStatus
    received_on: date
    promised_on: date | None
    completed_on: date | None
    price_cents: int
    notes: str
    procedure_id: int | None = None
    decision_rule: str = "guard_band"


class MeasurementPoint(NamedTuple):
    id: int
    job_id: int
    label: str
    nominal: Decimal
    unit: str
    tolerance_plus: Decimal
    tolerance_minus: Decimal
    uncertainty: Decimal
    as_found: Decimal | None
    as_left: Decimal | None
    parameter: str = ""


class Nonconformance(NamedTuple):
    id: int
    job_id: int
    code: str
    severity: Severity
    description: str
    status: NonconformanceStatus
    opened_by: str
    opened_on: date
    closed_by: str
    closed_on: date | None
    resolution: str


class Certificate(NamedTuple):
    id: int
    job_id: int
    number: str
    issued_on: date
    issued_by: str
    result: Decision
    next_due_on: date
    decision_rule: str = "guard_band"
    combined_uncertainty: Decimal | None = None
    expanded_uncertainty: Decimal | None = None
    coverage_factor: Decimal | None = None
    uncertainty_unit: str = ""
    supersedes_id: int | None = None
    amendment_reason: str = ""
    status: str = "current"
    reissue_kind: str = ""
    superseded_on: date | None = None


class InvoiceLine(NamedTuple):
    id: int
    invoice_id: int
    job_id: int | None
    description: str
    amount_cents: int
    loan_id: int | None = None


class Invoice(NamedTuple):
    id: int
    customer_id: int
    number: str
    status: InvoiceStatus
    issued_on: date | None
    total_cents: int
    lines: tuple[InvoiceLine, ...]
    due_on: date | None = None
    tax_rate_pct: Decimal = Decimal(0)
    tax_cents: int = 0
    currency: str = "EGP"

    @property
    def subtotal_cents(self) -> int:
        return self.total_cents - self.tax_cents


class Procedure(NamedTuple):
    """A calibration procedure template for one instrument type."""

    id: int
    code: str
    name: str
    instrument_type: str
    required_competency: int
    active: bool
    price_cents: int = 0
    temp_min_c: Decimal | None = None
    temp_max_c: Decimal | None = None
    humidity_min_pct: Decimal | None = None
    humidity_max_pct: Decimal | None = None
    env_policy: str = "warn"
    estimated_minutes: int = 60


class ProcedurePoint(NamedTuple):
    id: int
    procedure_id: int
    label: str
    nominal: Decimal
    unit: str
    tolerance_plus: Decimal
    tolerance_minus: Decimal
    uncertainty: Decimal
    sort_order: int
    parameter: str = ""


class AuditEntry(NamedTuple):
    id: int
    actor: str
    action: str
    entity_type: str
    entity_id: int
    detail: str
    created_at: str
