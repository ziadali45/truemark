"""The closed catalogue of data-quality checks a rule may run.

Each check is one set-based query over the live register: it
returns the offending entity, a human detail naming the defect,
and the age in days where age is the point. Rules only choose a
check, a severity and (where the check is age-based) a threshold;
no caller-supplied SQL or field name ever reaches a query, so the
catalogue is the whole surface a rule can express.
"""

from datetime import date
from typing import NamedTuple

from truemark.errors import ValidationError
from truemark.store import Store

_OPEN_JOBS = "('received', 'scheduled', 'in_progress', 'on_hold', 'awaiting_review')"


class CheckSpec(NamedTuple):
    entity_kind: str
    check_kind: str
    description: str
    uses_threshold: bool
    sql: str
    params: tuple[str, ...]


class Candidate(NamedTuple):
    entity_kind: str
    entity_id: int
    entity_code: str
    detail: str
    age_days: int | None


def _spec(
    entity: str, check: str, description: str, threshold: bool, sql: str, params: tuple[str, ...]
) -> CheckSpec:
    return CheckSpec(entity, check, description, threshold, sql, params)


CHECKS: tuple[CheckSpec, ...] = (
    _spec(
        "customer",
        "missing_email",
        "active customer with no email address on file",
        False,
        "SELECT id AS entity_id, code AS entity_code, NULL AS age_days,"
        " 'customer ' || code || ' has no email address' AS detail"
        " FROM customers WHERE active = 1 AND TRIM(email) = '' ORDER BY code",
        (),
    ),
    _spec(
        "customer",
        "missing_address",
        "active customer with no postal address on file",
        False,
        "SELECT id AS entity_id, code AS entity_code, NULL AS age_days,"
        " 'customer ' || code || ' has no postal address' AS detail"
        " FROM customers WHERE active = 1 AND TRIM(address) = '' ORDER BY code",
        (),
    ),
    _spec(
        "customer",
        "inactive_with_open_jobs",
        "inactive customer still holding open calibration jobs",
        False,
        "SELECT c.id AS entity_id, c.code AS entity_code,"
        " CAST(julianday(?) - julianday(MIN(j.received_on)) AS INTEGER) AS age_days,"
        " 'inactive customer ' || c.code || ' holds ' || COUNT(j.id)"
        " || ' open job(s)' AS detail FROM customers c"
        " JOIN instruments i ON i.customer_id = c.id"
        " JOIN calibration_jobs j ON j.instrument_id = i.id"
        f" WHERE c.active = 0 AND j.status IN {_OPEN_JOBS}"
        " GROUP BY c.id, c.code ORDER BY c.code",
        ("as_of",),
    ),
    _spec(
        "instrument",
        "overdue_calibration",
        "active instrument past its next due date by more than the threshold",
        True,
        "SELECT id AS entity_id, code AS entity_code,"
        " CAST(julianday(?) - julianday(next_due_on) AS INTEGER) AS age_days,"
        " 'instrument ' || code || ' was due ' || next_due_on AS detail"
        " FROM instruments WHERE status = 'active' AND next_due_on IS NOT NULL"
        " AND julianday(?) - julianday(next_due_on) > ? ORDER BY next_due_on, code",
        ("as_of", "as_of", "threshold"),
    ),
    _spec(
        "instrument",
        "never_calibrated",
        "active instrument with no calibration date recorded",
        False,
        "SELECT id AS entity_id, code AS entity_code, NULL AS age_days,"
        " 'instrument ' || code || ' has never been calibrated' AS detail"
        " FROM instruments WHERE status = 'active'"
        " AND last_calibrated_on IS NULL ORDER BY code",
        (),
    ),
    _spec(
        "instrument",
        "missing_manufacturer",
        "active instrument with no manufacturer recorded",
        False,
        "SELECT id AS entity_id, code AS entity_code, NULL AS age_days,"
        " 'instrument ' || code || ' has no manufacturer' AS detail"
        " FROM instruments WHERE status = 'active'"
        " AND TRIM(manufacturer) = '' ORDER BY code",
        (),
    ),
    _spec(
        "job",
        "stale_open",
        "open job received more than the threshold days ago",
        True,
        "SELECT id AS entity_id, code AS entity_code,"
        " CAST(julianday(?) - julianday(received_on) AS INTEGER) AS age_days,"
        " 'job ' || code || ' open since ' || received_on AS detail"
        f" FROM calibration_jobs WHERE status IN {_OPEN_JOBS}"
        " AND julianday(?) - julianday(received_on) > ? ORDER BY received_on, code",
        ("as_of", "as_of", "threshold"),
    ),
    _spec(
        "job",
        "unassigned_open",
        "open job with no technician after the threshold days",
        True,
        "SELECT id AS entity_id, code AS entity_code,"
        " CAST(julianday(?) - julianday(received_on) AS INTEGER) AS age_days,"
        " 'job ' || code || ' has no technician' AS detail"
        f" FROM calibration_jobs WHERE status IN {_OPEN_JOBS}"
        " AND technician_id IS NULL"
        " AND julianday(?) - julianday(received_on) > ? ORDER BY received_on, code",
        ("as_of", "as_of", "threshold"),
    ),
    _spec(
        "job",
        "missing_promised",
        "open job with no promised date after the threshold days",
        True,
        "SELECT id AS entity_id, code AS entity_code,"
        " CAST(julianday(?) - julianday(received_on) AS INTEGER) AS age_days,"
        " 'job ' || code || ' has no promised date' AS detail"
        f" FROM calibration_jobs WHERE status IN {_OPEN_JOBS}"
        " AND promised_on IS NULL"
        " AND julianday(?) - julianday(received_on) > ? ORDER BY received_on, code",
        ("as_of", "as_of", "threshold"),
    ),
    _spec(
        "job",
        "past_promised",
        "open job past its promised date by more than the threshold",
        True,
        "SELECT id AS entity_id, code AS entity_code,"
        " CAST(julianday(?) - julianday(promised_on) AS INTEGER) AS age_days,"
        " 'job ' || code || ' was promised ' || promised_on AS detail"
        f" FROM calibration_jobs WHERE status IN {_OPEN_JOBS}"
        " AND promised_on IS NOT NULL"
        " AND julianday(?) - julianday(promised_on) > ? ORDER BY promised_on, code",
        ("as_of", "as_of", "threshold"),
    ),
)


def find_check(entity_kind: str, check_kind: str) -> CheckSpec:
    """The catalogue entry for a pair, refused loudly when unknown."""
    for spec in CHECKS:
        if spec.entity_kind == entity_kind.strip() and spec.check_kind == check_kind.strip():
            return spec
    known = ", ".join(f"{s.entity_kind}.{s.check_kind}" for s in CHECKS)
    raise ValidationError(f"unknown data-quality check {entity_kind}.{check_kind}; use: {known}")


def entity_kinds() -> tuple[str, ...]:
    """Entity kinds the catalogue covers, in catalogue order."""
    kinds: list[str] = []
    for spec in CHECKS:
        if spec.entity_kind not in kinds:
            kinds.append(spec.entity_kind)
    return tuple(kinds)


def run_check(
    store: Store, spec: CheckSpec, *, as_of: date, threshold_days: int
) -> list[Candidate]:
    """Execute one catalogue check; values are always bound."""
    values = {"as_of": as_of.isoformat(), "threshold": threshold_days}
    rows = store.query_all(spec.sql, tuple(values[name] for name in spec.params))
    return [
        Candidate(
            entity_kind=spec.entity_kind,
            entity_id=int(row["entity_id"]),
            entity_code=str(row["entity_code"]),
            detail=str(row["detail"]),
            age_days=None if row["age_days"] is None else int(row["age_days"]),
        )
        for row in rows
    ]
