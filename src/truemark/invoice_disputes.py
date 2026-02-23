"""Invoice disputes: open, respond, resolve, with credit linkage.

A dispute freezes part of an issued invoice's balance while the
customer's objection is examined. The disputed total across open
disputes can never exceed the balance still owing, so the same
money is not argued over twice. Resolution is explicit: a credit
note linked to the dispute, a rebill, or no action with the
response on record. Rejection and withdrawal are separate endings,
so reporting can tell a refused claim from a dropped one.
"""

from datetime import date
from typing import NamedTuple

from truemark import records
from truemark.dates import parse_date
from truemark.errors import BlockedError, ValidationError
from truemark.money import require_cents
from truemark.payments import invoice_balance
from truemark.payments_credit import issue_credit_note
from truemark.store import Store
from truemark.validation import require_choice, require_code, require_text

CATEGORIES = ("price", "quality", "quantity", "tax", "other")
STATUSES = ("open", "responded", "resolved", "rejected", "withdrawn")
RESOLUTIONS = ("credit", "rebill", "no_action")


class InvoiceDispute(NamedTuple):
    id: int
    code: str
    invoice_id: int
    category: str
    disputed_cents: int
    status: str
    reason: str
    opened_by: str
    opened_on: date
    response: str
    responded_by: str
    responded_on: date | None
    resolution: str
    resolved_by: str
    resolved_on: date | None
    credit_note_id: int | None


_COLUMNS = (
    "id, code, invoice_id, category, disputed_cents, status, reason,"
    " opened_by, opened_on, response, responded_by, responded_on,"
    " resolution, resolved_by, resolved_on, credit_note_id"
)


def open_dispute(
    store: Store,
    *,
    actor: str,
    code: str,
    invoice_id: int,
    category: str,
    disputed_cents: int,
    reason: str,
    opened_on: str,
) -> InvoiceDispute:
    cleaned = require_code("code", code)
    require_choice("category", category, CATEGORIES)
    amount = require_cents("disputed", disputed_cents)
    if amount == 0:
        raise ValidationError("disputed amount must be positive")
    day = parse_date("opened_on", opened_on)
    with store.mutation(actor) as actor:
        balance = invoice_balance(store, invoice_id)
        if balance.status != "issued":
            raise BlockedError(
                f"invoice {balance.number} is {balance.status}; only issued invoices dispute"
            )
        already = records.count_where(
            store,
            "SELECT COALESCE(SUM(disputed_cents), 0) FROM invoice_disputes"
            " WHERE invoice_id = ? AND status IN ('open', 'responded')",
            (invoice_id,),
        )
        if already + amount > balance.balance_cents:
            raise BlockedError(
                f"disputed {already + amount} exceeds invoice {balance.number}"
                f" balance {balance.balance_cents}"
            )
        dispute_id = records.create_coded(
            store,
            actor,
            "invoice_disputes",
            "invoice dispute",
            "invoice_dispute",
            cleaned,
            {
                "invoice_id": invoice_id,
                "category": category,
                "disputed_cents": amount,
                "reason": require_text("reason", reason, max_length=1000),
                "opened_by": actor,
                "opened_on": day.isoformat(),
            },
            audit_action="invoice.dispute_open",
            audit_entity=("invoice", invoice_id),
            audit_detail=f"{balance.number}:{cleaned}:{amount}",
        )
    return get_dispute(store, dispute_id)


def get_dispute(store: Store, dispute_id: int) -> InvoiceDispute:
    args = (store, InvoiceDispute, "invoice_disputes", _COLUMNS)
    return records.get_record(*args, dispute_id, "invoice dispute")


def list_disputes(
    store: Store,
    *,
    invoice_id: int | None = None,
    status: str | None = None,
    limit: int | None = None,
    offset: int = 0,
) -> list[InvoiceDispute]:
    records.validate_status("invoice dispute", status, STATUSES)
    args = (store, InvoiceDispute, "invoice_disputes", _COLUMNS)
    filters = [("invoice_id", invoice_id), ("status", status)]
    return records.list_filtered(*args, filters, "opened_on, code", (limit, offset))


def _move(
    store: Store, actor: str, dispute: InvoiceDispute, fields: dict[str, object], action: str
) -> InvoiceDispute:
    records.update_fields(store, "invoice_disputes", dispute.id, fields)
    records.audit_change(store, actor, action, "invoice_dispute", dispute.id, dispute.code)
    return get_dispute(store, dispute.id)


def _require_day(dispute: InvoiceDispute, day: date, label: str) -> None:
    if day < dispute.opened_on:
        raise ValidationError(f"{label} is before opened_on")


def respond_dispute(
    store: Store, *, actor: str, dispute_id: int, response: str, responded_on: str
) -> InvoiceDispute:
    day = parse_date("responded_on", responded_on)
    text = require_text("response", response, max_length=1000)
    with store.mutation(actor) as actor:
        dispute = get_dispute(store, dispute_id)
        records.require_status("invoice dispute", dispute.code, dispute.status, "open")
        _require_day(dispute, day, "responded_on")
        fields: dict[str, object] = {
            "status": "responded",
            "response": text,
            "responded_by": actor,
            "responded_on": day.isoformat(),
        }
        return _move(store, actor, dispute, fields, "invoice.dispute_respond")


def withdraw_dispute(
    store: Store, *, actor: str, dispute_id: int, withdrawn_on: str
) -> InvoiceDispute:
    day = parse_date("withdrawn_on", withdrawn_on)
    with store.mutation(actor) as actor:
        dispute = get_dispute(store, dispute_id)
        if dispute.status not in ("open", "responded"):
            raise BlockedError(f"dispute {dispute.code} is {dispute.status}; cannot withdraw")
        _require_day(dispute, day, "withdrawn_on")
        fields: dict[str, object] = {
            "status": "withdrawn",
            "resolved_by": actor,
            "resolved_on": day.isoformat(),
        }
        return _move(store, actor, dispute, fields, "invoice.dispute_withdraw")


def resolve_dispute(
    store: Store,
    *,
    actor: str,
    dispute_id: int,
    outcome: str,
    resolved_on: str,
    credit_code: str | None = None,
    credit_cents: int | None = None,
) -> InvoiceDispute:
    """Close a responded dispute; a credit outcome issues and links the note."""
    require_choice("outcome", outcome, (*RESOLUTIONS, "rejected"))
    day = parse_date("resolved_on", resolved_on)
    if outcome == "credit" and not credit_code:
        raise ValidationError("credit outcome requires a credit_code")
    if outcome != "credit" and credit_code:
        raise ValidationError("credit_code only applies to a credit outcome")
    with store.mutation(actor) as actor:
        dispute = get_dispute(store, dispute_id)
        records.require_status("invoice dispute", dispute.code, dispute.status, "responded")
        _require_day(dispute, day, "resolved_on")
        credit_note_id: int | None = None
        if outcome == "credit":
            amount = dispute.disputed_cents if credit_cents is None else credit_cents
            if amount <= 0 or amount > dispute.disputed_cents:
                raise ValidationError("credit amount must be within the disputed amount")
            note = issue_credit_note(
                store,
                actor=actor,
                invoice_id=dispute.invoice_id,
                code=str(credit_code),
                amount_cents=amount,
                reason=f"Dispute {dispute.code}: {dispute.reason}",
                issued_on=day.isoformat(),
            )
            credit_note_id = note.id
        fields: dict[str, object] = {
            "status": "rejected" if outcome == "rejected" else "resolved",
            "resolution": "" if outcome == "rejected" else outcome,
            "resolved_by": actor,
            "resolved_on": day.isoformat(),
            "credit_note_id": credit_note_id,
        }
        return _move(store, actor, dispute, fields, "invoice.dispute_resolve")


class DisputeAging(NamedTuple):
    bucket: str
    disputes: int
    disputed_cents: int
    oldest_opened_on: date | None


_AGING_BUCKETS = (("0-7", 7), ("8-30", 30), ("31-60", 60), ("61+", None))


def dispute_aging(store: Store, *, as_of: str) -> list[DisputeAging]:
    """Open and responded disputes by age, oldest money visible."""
    day = parse_date("as_of", as_of)
    rows = store.query_all(
        "SELECT opened_on, disputed_cents FROM invoice_disputes"
        " WHERE status IN ('open', 'responded') AND opened_on <= ?"
        " ORDER BY opened_on, id",
        (day.isoformat(),),
    )
    aging: list[DisputeAging] = []
    for label, ceiling in _AGING_BUCKETS:
        floor = 0 if label == "0-7" else int(label.split("-")[0].rstrip("+"))
        members = [
            row
            for row in rows
            if floor <= (day - date.fromisoformat(str(row["opened_on"]))).days
            and (
                ceiling is None or (day - date.fromisoformat(str(row["opened_on"]))).days <= ceiling
            )
        ]
        aging.append(
            DisputeAging(
                label,
                len(members),
                sum(int(row["disputed_cents"]) for row in members),
                date.fromisoformat(str(members[0]["opened_on"])) if members else None,
            )
        )
    return aging


class DisputeSummary(NamedTuple):
    status: str
    disputes: int
    disputed_cents: int
    credited_cents: int


def dispute_summary(store: Store) -> list[DisputeSummary]:
    """Counts and money per status, credited total on resolved rows."""
    rows = store.query_all(
        "SELECT d.status, COUNT(*) AS disputes,"
        " COALESCE(SUM(d.disputed_cents), 0) AS disputed,"
        " COALESCE(SUM(c.amount_cents), 0) AS credited"
        " FROM invoice_disputes d"
        " LEFT JOIN credit_notes c ON c.id = d.credit_note_id"
        " GROUP BY d.status",
        (),
    )
    by_status = {str(row["status"]): row for row in rows}
    summary: list[DisputeSummary] = []
    for status in STATUSES:
        row = by_status.get(status)
        summary.append(
            DisputeSummary(
                status,
                int(row["disputes"]) if row else 0,
                int(row["disputed"]) if row else 0,
                int(row["credited"]) if row else 0,
            )
        )
    return summary


class DisputeCategory(NamedTuple):
    category: str
    disputes: int
    still_open: int
    disputed_cents: int
    credited_cents: int
    credit_share_pct: float
    median_days_to_resolve: float | None


def dispute_categories(store: Store) -> list[DisputeCategory]:
    """Where disputes come from and what they cost, per category.

    Credit share is credited over disputed for the category, so a
    category the laboratory keeps conceding stands out from one it
    mostly defends. Median resolution time counts only disputes
    that reached a resolved or rejected ending.
    """
    rows = store.query_all(
        "SELECT d.category, d.status, d.disputed_cents, d.opened_on, d.resolved_on,"
        " COALESCE(c.amount_cents, 0) AS credited"
        " FROM invoice_disputes d"
        " LEFT JOIN credit_notes c ON c.id = d.credit_note_id"
        " ORDER BY d.category, d.opened_on, d.id",
        (),
    )
    report: list[DisputeCategory] = []
    for category in CATEGORIES:
        members = [row for row in rows if str(row["category"]) == category]
        disputed = sum(int(row["disputed_cents"]) for row in members)
        credited = sum(int(row["credited"]) for row in members)
        durations = sorted(
            (
                date.fromisoformat(str(row["resolved_on"]))
                - date.fromisoformat(str(row["opened_on"]))
            ).days
            for row in members
            if row["resolved_on"] is not None and str(row["status"]) in ("resolved", "rejected")
        )
        median: float | None = None
        if durations:
            middle = len(durations) // 2
            median = (
                float(durations[middle])
                if len(durations) % 2
                else (durations[middle - 1] + durations[middle]) / 2
            )
        report.append(
            DisputeCategory(
                category,
                len(members),
                sum(1 for row in members if str(row["status"]) in ("open", "responded")),
                disputed,
                credited,
                round(100.0 * credited / disputed, 1) if disputed else 0.0,
                median,
            )
        )
    return report
