"""Retention policies per record type and legal holds.

A policy states how long a record type is kept and on what
basis (accreditation requirement, tax law, contract). A legal
hold overrides every policy: records under an active hold are
never eligible for archival, whether the hold names one record,
every record of a type, or everything belonging to a customer.
Holds are released explicitly with a reason; releasing never
deletes the hold, so the period of protection stays auditable.
"""

from datetime import date
from typing import NamedTuple

from truemark import records
from truemark.dates import parse_date
from truemark.errors import ValidationError
from truemark.retention import RECORD_TYPES
from truemark.store import Store
from truemark.validation import optional_text


class RetentionPolicy(NamedTuple):
    id: int
    record_type: str
    retention_years: int
    basis: str
    updated_on: date
    updated_by: str


POLICY_COLUMNS = "id, record_type, retention_years, basis, updated_on, updated_by"


class LegalHold(NamedTuple):
    id: int
    code: str
    record_type: str
    record_id: int | None
    customer_id: int | None
    reason: str
    placed_on: date
    placed_by: str
    released_on: date | None
    released_by: str
    release_reason: str
    status: str


HOLD_COLUMNS = (
    "id, code, record_type, record_id, customer_id, reason, placed_on, placed_by, "
    "released_on, released_by, release_reason, status"
)


def _require_record_type(record_type: str) -> str:
    cleaned = record_type.strip()
    if cleaned not in RECORD_TYPES:
        raise ValidationError(f"unknown record type: {record_type}")
    return cleaned


def set_policy(
    store: Store,
    *,
    actor: str,
    record_type: str,
    retention_years: int,
    basis: str | None = None,
    on: str,
) -> RetentionPolicy:
    cleaned = _require_record_type(record_type)
    if not 1 <= retention_years <= 50:
        raise ValidationError("retention_years must be between 1 and 50")
    day = parse_date("on", on)
    fields = {
        "retention_years": retention_years,
        "basis": optional_text("basis", basis),
        "updated_on": day.isoformat(),
        "updated_by": actor,
    }
    with store.mutation(actor) as actor:
        existing = store.query_one(
            "SELECT id FROM retention_policies WHERE record_type = ?", (cleaned,)
        )
        if existing is None:
            policy_id = records.insert_fields(
                store, "retention_policies", {"record_type": cleaned, **fields}
            )
        else:
            policy_id = int(existing["id"])
            records.update_fields(store, "retention_policies", policy_id, fields)
        records.audit_change(
            store, actor, "retention.policy", "retention_policy", policy_id, cleaned
        )
    return records.get_record(
        store, RetentionPolicy, "retention_policies", POLICY_COLUMNS, policy_id, "retention policy"
    )


def list_policies(store: Store) -> list[RetentionPolicy]:
    return records.list_filtered(
        store, RetentionPolicy, "retention_policies", POLICY_COLUMNS, [], "record_type"
    )


def policy_years(store: Store, record_type: str, *, default: int = 7) -> int:
    row = store.query_one(
        "SELECT retention_years FROM retention_policies WHERE record_type = ?",
        (_require_record_type(record_type),),
    )
    return int(row["retention_years"]) if row is not None else default
