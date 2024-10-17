"""Declarations: entity shapes and enumerations shared across layers.

These dataclasses are the vocabulary of the domain. Persistence maps rows to
them; the CLI renders them; neither invents its own field names.
"""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import Enum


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


@dataclass(frozen=True)
class Customer:
    id: int
    code: str
    name: str
    email: str
    active: bool


@dataclass(frozen=True)
class Technician:
    id: int
    code: str
    name: str
    email: str
    competency_level: int
    active: bool


@dataclass(frozen=True)
class ReferenceStandard:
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

    def is_expired_on(self, day: date) -> bool:
        return day > self.expires_on


@dataclass(frozen=True)
class Instrument:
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


@dataclass(frozen=True)
class CalibrationJob:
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


@dataclass(frozen=True)
class MeasurementPoint:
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


@dataclass(frozen=True)
class Nonconformance:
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


@dataclass(frozen=True)
class Certificate:
    id: int
    job_id: int
    number: str
    issued_on: date
    issued_by: str
    result: Decision
    next_due_on: date


@dataclass(frozen=True)
class InvoiceLine:
    id: int
    invoice_id: int
    job_id: int
    description: str
    amount_cents: int


@dataclass(frozen=True)
class Invoice:
    id: int
    customer_id: int
    number: str
    status: InvoiceStatus
    issued_on: date | None
    total_cents: int
    lines: tuple[InvoiceLine, ...]


@dataclass(frozen=True)
class Procedure:
    """A calibration procedure template for one instrument type."""

    id: int
    code: str
    name: str
    instrument_type: str
    required_competency: int
    active: bool


@dataclass(frozen=True)
class ProcedurePoint:
    id: int
    procedure_id: int
    label: str
    nominal: Decimal
    unit: str
    tolerance_plus: Decimal
    tolerance_minus: Decimal
    uncertainty: Decimal
    sort_order: int


@dataclass(frozen=True)
class AuditEntry:
    id: int
    actor: str
    action: str
    entity_type: str
    entity_id: int
    detail: str
    created_at: str
