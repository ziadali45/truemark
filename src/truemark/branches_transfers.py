"""Inter-branch transfers of standards and instruments, with custody.

Dispatching opens a transfer and (for standards) keeps the origin
branch until receipt, so the standard is visibly in transit rather
than belonging nowhere. Receiving at the destination moves the
standard's branch, or records a custody transfer event at the
destination branch for a customer instrument. A second open
transfer for the same entity is refused.
"""

from datetime import date
from typing import NamedTuple

from truemark import records
from truemark.branches import get_branch, require_active_branch
from truemark.custody import CustodyEventType, parse_condition, record_event
from truemark.dates import optional_date, parse_date
from truemark.errors import BlockedError, InvalidTransitionError, ValidationError
from truemark.instruments import get_instrument
from truemark.standards import get_standard
from truemark.store import Store
from truemark.validation import optional_text, require_code


class BranchTransfer(NamedTuple):
    id: int
    code: str
    entity_kind: str
    standard_id: int | None
    instrument_id: int | None
    from_branch_id: int
    to_branch_id: int
    status: str
    dispatched_on: date
    dispatched_by: str
    expected_on: date | None = None
    received_on: date | None = None
    received_by: str = ""
    condition_on_receipt: str = ""
    notes: str = ""


_COLUMNS = (
    "id, code, entity_kind, standard_id, instrument_id, from_branch_id, to_branch_id,"
    " status, dispatched_on, dispatched_by, expected_on, received_on, received_by,"
    " condition_on_receipt, notes"
)


def _require_in_transit(store: Store, transfer_id: int) -> BranchTransfer:
    transfer = get_transfer(store, transfer_id)
    if transfer.status != "in_transit":
        raise InvalidTransitionError(
            f"transfer {transfer.code} is {transfer.status}, not in transit"
        )
    return transfer


def get_transfer(store: Store, transfer_id: int) -> BranchTransfer:
    return records.get_record(
        store, BranchTransfer, "branch_transfers", _COLUMNS, transfer_id, "transfer"
    )


def dispatch_transfer(
    store: Store,
    *,
    actor: str,
    code: str,
    from_branch_id: int,
    to_branch_id: int,
    dispatched_on: str,
    standard_id: int | None = None,
    instrument_id: int | None = None,
    expected_on: str | None = None,
    notes: str = "",
) -> BranchTransfer:
    cleaned_code = require_code("code", code)
    if (standard_id is None) == (instrument_id is None):
        raise ValidationError("exactly one of standard_id or instrument_id is required")
    if from_branch_id == to_branch_id:
        raise ValidationError("from_branch and to_branch must differ")
    origin = require_active_branch(store, from_branch_id)
    destination = require_active_branch(store, to_branch_id)
    dispatched = parse_date("dispatched_on", dispatched_on)
    expected = optional_date("expected_on", expected_on)
    if expected is not None and expected < dispatched:
        raise ValidationError("expected_on is before dispatched_on")
    kind, entity_id, entity_code = _entity(store, standard_id, instrument_id)
    with store.mutation(actor) as actor:
        records.ensure_unique_code(store, "branch_transfers", cleaned_code, "transfer")
        open_row = store.query_one(
            f"SELECT code FROM branch_transfers WHERE {kind}_id = ? AND status = 'in_transit'",
            (entity_id,),
        )
        if open_row is not None:
            raise BlockedError(f"{kind} {entity_code} already in transit under {open_row['code']}")
        transfer_id = store.insert(
            "INSERT INTO branch_transfers (code, entity_kind, standard_id, instrument_id,"
            " from_branch_id, to_branch_id, dispatched_on, dispatched_by, expected_on, notes)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                cleaned_code,
                kind,
                standard_id,
                instrument_id,
                from_branch_id,
                to_branch_id,
                dispatched.isoformat(),
                actor,
                expected.isoformat() if expected else None,
                optional_text("notes", notes),
            ),
        )
        detail = f"{entity_code}: {origin.code} -> {destination.code}"
        records.audit_change(
            store, actor, "transfer.dispatch", "branch_transfer", transfer_id, detail
        )
    return get_transfer(store, transfer_id)


def _entity(
    store: Store, standard_id: int | None, instrument_id: int | None
) -> tuple[str, int, str]:
    if standard_id is not None:
        standard = get_standard(store, standard_id)
        if not standard.active:
            raise BlockedError(f"standard {standard.code} is inactive")
        return "standard", standard_id, standard.code
    if instrument_id is None:  # caller checks exactly-one; keep total
        raise ValidationError("exactly one of standard_id or instrument_id is required")
    instrument = get_instrument(store, instrument_id)
    if instrument.status.value == "retired":
        raise BlockedError(f"instrument {instrument.code} is retired")
    return "instrument", instrument_id, instrument.code


def receive_transfer(
    store: Store,
    *,
    actor: str,
    transfer_id: int,
    received_on: str,
    condition: str = "good",
    notes: str = "",
) -> BranchTransfer:
    received = parse_date("received_on", received_on)
    parsed_condition = parse_condition(condition)
    with store.mutation(actor) as actor:
        transfer = _require_in_transit(store, transfer_id)
        if received < transfer.dispatched_on:
            raise ValidationError("received_on is before dispatched_on")
        destination = get_branch(store, transfer.to_branch_id)
        store.execute(
            "UPDATE branch_transfers SET status = 'received', received_on = ?,"
            " received_by = ?, condition_on_receipt = ? WHERE id = ?",
            (received.isoformat(), actor, parsed_condition.value, transfer_id),
        )
        if transfer.standard_id is not None:
            store.execute(
                "UPDATE reference_standards SET branch_id = ? WHERE id = ?",
                (transfer.to_branch_id, transfer.standard_id),
            )
        elif transfer.instrument_id is not None:
            record_event(
                store,
                actor=actor,
                instrument_id=transfer.instrument_id,
                job_id=None,
                event_type=CustodyEventType.TRANSFER,
                condition=parsed_condition,
                location=destination.code,
                notes=notes or f"received under transfer {transfer.code}",
                expected_return_on=None,
                occurred_on=received,
            )
        records.audit_change(
            store, actor, "transfer.receive", "branch_transfer", transfer_id, destination.code
        )
    return get_transfer(store, transfer_id)


def cancel_transfer(
    store: Store, *, actor: str, transfer_id: int, reason: str = ""
) -> BranchTransfer:
    """Cancel an in-transit transfer; the entity stays at its origin."""
    with store.mutation(actor) as actor:
        transfer = _require_in_transit(store, transfer_id)
        store.execute(
            "UPDATE branch_transfers SET status = 'cancelled' WHERE id = ?", (transfer_id,)
        )
        records.audit_change(
            store,
            actor,
            "transfer.cancel",
            "branch_transfer",
            transfer_id,
            optional_text("reason", reason) or transfer.code,
        )
    return get_transfer(store, transfer_id)


def list_transfers(
    store: Store,
    *,
    status: str | None = None,
    branch_id: int | None = None,
    limit: int | None = None,
    offset: int = 0,
) -> list[BranchTransfer]:
    if status is not None and status not in ("in_transit", "received", "cancelled"):
        raise ValidationError(f"unknown transfer status: {status}")
    if branch_id is not None:
        get_branch(store, branch_id)
    return records.list_page(
        store,
        BranchTransfer,
        f"SELECT {_COLUMNS} FROM branch_transfers"
        " WHERE (? IS NULL OR status = ?)"
        " AND (? IS NULL OR from_branch_id = ? OR to_branch_id = ?)"
        " ORDER BY dispatched_on, code",
        (status, status, branch_id, branch_id, branch_id),
        limit=limit,
        offset=offset,
    )
