"""Record retention reporting.

Quality records must be kept for a defined period. This module
reports which records fall outside the retention window and
are eligible for archival, without deleting anything: archival
is a management decision, and the report is the evidence base.
"""

from datetime import date
from typing import NamedTuple

from truemark.dates import parse_date
from truemark.errors import ValidationError
from truemark.store import Store


class RetentionBucket(NamedTuple):
    record_type: str
    total: int
    within_retention: int
    eligible_for_archive: int
    oldest_on: date | None


QUERIES: tuple[tuple[str, str, str], ...] = (
    ("calibration_jobs", "completed_on", "status = 'completed'"),
    ("certificates", "issued_on", "status != 'void'"),
    ("invoices", "issued_on", "status IN ('issued', 'paid')"),
    ("audit_findings", "raised_on", "status = 'closed'"),
    ("pt_rounds", "closed_on", "status = 'closed'"),
    ("notification_batches", "created_on", "status = 'exported'"),
    ("subcontract_orders", "returned_on", "status = 'returned'"),
)

RECORD_TYPES = tuple(table for table, _, _ in QUERIES)

# Record types whose rows carry a customer link a legal hold can
# target, with the join from the record table (alias ``t``) to it.
CUSTOMER_LINK = {
    "calibration_jobs": "JOIN instruments i ON i.id = t.instrument_id",
    "certificates": "JOIN calibration_jobs j ON j.id = t.job_id"
    " JOIN instruments i ON i.id = j.instrument_id",
    "invoices": "",
}
CUSTOMER_COLUMN = {
    "calibration_jobs": "i.customer_id",
    "certificates": "i.customer_id",
    "invoices": "t.customer_id",
}


def record_query(record_type: str) -> tuple[str, str]:
    """The retention date column and eligibility condition for a type."""
    for table, date_column, condition in QUERIES:
        if table == record_type:
            return date_column, condition
    raise ValidationError(f"unknown record type: {record_type}")


def retention_report(
    store: Store, *, as_of: str, retention_years: int = 7
) -> list[RetentionBucket]:
    if retention_years < 1 or retention_years > 50:
        raise ValidationError("retention_years must be between 1 and 50")
    day = parse_date("as_of", as_of)
    cutoff = _cutoff(day, retention_years)
    buckets: list[RetentionBucket] = []
    for table, date_column, condition in QUERIES:
        row = store.query_one(
            f"SELECT COUNT(*) AS total,"
            f" SUM(CASE WHEN {date_column} < ? THEN 1 ELSE 0 END) AS eligible,"
            f" MIN({date_column}) AS oldest"
            f" FROM {table} WHERE {condition} AND {date_column} IS NOT NULL",
            (cutoff.isoformat(),),
        )
        total = int(row["total"]) if row is not None else 0
        eligible = int(row["eligible"] or 0) if row is not None else 0
        oldest = (
            date.fromisoformat(str(row["oldest"]))
            if row is not None and row["oldest"] is not None
            else None
        )
        buckets.append(
            RetentionBucket(
                record_type=table,
                total=total,
                within_retention=total - eligible,
                eligible_for_archive=eligible,
                oldest_on=oldest,
            )
        )
    return buckets


def _cutoff(day: date, retention_years: int) -> date:
    try:
        return day.replace(year=day.year - retention_years)
    except ValueError:  # 29 February in a non-leap target year
        return day.replace(year=day.year - retention_years, day=28)


def retention_cutoff(*, as_of: str, retention_years: int = 7) -> date:
    return _cutoff(parse_date("as_of", as_of), retention_years)
