"""Legal holds over quality records."""

from datetime import date

from truemark import records
from truemark.customers import get_customer
from truemark.dates import parse_date
from truemark.errors import BlockedError
from truemark.retention import RECORD_TYPES
from truemark.retention_policy import HOLD_COLUMNS, LegalHold
from truemark.store import Store
from truemark.validation import require_code, require_text


def place_hold(
    store: Store,
    *,
    actor: str,
    code: str,
    record_type: str,
    reason: str,
    placed_on: str,
    record_id: int | None = None,
    customer_id: int | None = None,
) -> LegalHold:
    """Place a hold on one record, a record type, or a customer's records.

    With neither record nor customer named, the hold covers every
    record of the type — the blunt instrument for a dispute whose
    scope is not yet known.
    """
    cleaned = require_code("code", code)
    if record_type not in RECORD_TYPES:
        raise BlockedError(f"unknown record type: {record_type}")
    day = parse_date("placed_on", placed_on)
    with store.mutation(actor) as actor:
        if customer_id is not None:
            get_customer(store, customer_id)
        hold_id = records.create_coded(
            store,
            actor,
            "legal_holds",
            "legal hold",
            "legal_hold",
            cleaned,
            {
                "record_type": record_type,
                "record_id": record_id,
                "customer_id": customer_id,
                "reason": require_text("reason", reason, max_length=1000),
                "placed_on": day.isoformat(),
                "placed_by": actor,
            },
            audit_action="legal_hold.place",
        )
    return get_hold(store, hold_id)


def get_hold(store: Store, hold_id: int) -> LegalHold:
    return records.get_record(store, LegalHold, "legal_holds", HOLD_COLUMNS, hold_id, "legal hold")


def release_hold(
    store: Store, *, actor: str, hold_id: int, released_on: str, reason: str
) -> LegalHold:
    day = parse_date("released_on", released_on)
    with store.mutation(actor) as actor:
        hold = get_hold(store, hold_id)
        records.require_status("legal hold", hold.code, hold.status, "active")
        if day < hold.placed_on:
            raise BlockedError("released_on must not be before placed_on")
        records.update_fields(
            store,
            "legal_holds",
            hold_id,
            {
                "status": "released",
                "released_on": day.isoformat(),
                "released_by": actor,
                "release_reason": require_text("reason", reason, max_length=1000),
            },
        )
        records.audit_change(store, actor, "legal_hold.release", "legal_hold", hold_id, hold.code)
    return get_hold(store, hold_id)


def list_holds(
    store: Store,
    *,
    status: str | None = None,
    record_type: str | None = None,
    limit: int | None = None,
    offset: int = 0,
) -> list[LegalHold]:
    records.validate_status("legal hold", status, ("active", "released"))
    filters = [("status", status), ("record_type", record_type)]
    return records.list_filtered(
        store,
        LegalHold,
        "legal_holds",
        HOLD_COLUMNS,
        filters,
        "placed_on DESC, code",
        page=(limit, offset),
    )


def active_hold_count(store: Store, record_type: str) -> int:
    row = records.require_row(
        store,
        "SELECT COUNT(*) AS total FROM legal_holds WHERE record_type = ? AND status = 'active'",
        (record_type,),
        "hold count query returned no row",
    )
    return int(row["total"])


def record_is_held(
    store: Store, record_type: str, record_id: int, *, customer_id: int | None = None
) -> bool:
    """True when an active hold covers this record directly or by scope."""
    row = store.query_one(
        "SELECT id FROM legal_holds WHERE record_type = ? AND status = 'active'"
        " AND (record_id = ? OR (record_id IS NULL AND customer_id IS NULL)"
        " OR (customer_id IS NOT NULL AND customer_id = ?)) LIMIT 1",
        (record_type, record_id, customer_id),
    )
    return row is not None


def hold_age_days(hold: LegalHold, *, as_of: date) -> int:
    end = hold.released_on or as_of
    return max(0, (end - hold.placed_on).days)
