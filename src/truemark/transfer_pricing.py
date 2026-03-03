"""Inter-branch transfer pricing: rules, charges, settlement.

When one site calibrates for another, the performing branch
charges the owning branch at base cost plus the agreed markup
and fixed fee. Rules are route- and service-specific and dated,
so a charge always prices under the rule in force on its day;
the charge snapshots route, kind and every money component, so
later rule edits never rewrite history. Settlement reporting
nets the two directions of a route pair for the period.
"""

from datetime import date
from typing import NamedTuple

from truemark import records
from truemark.branches import require_active_branch
from truemark.dates import optional_date, parse_date
from truemark.errors import ConflictError, ValidationError
from truemark.money import require_cents
from truemark.store import Store
from truemark.validation import optional_text, require_choice, require_code

SERVICE_KINDS = ("calibration", "repair", "consulting", "expedited")
CHARGE_STATUSES = ("issued", "settled", "waived")


class TransferPriceRule(NamedTuple):
    id: int
    code: str
    from_branch_id: int
    to_branch_id: int
    service_kind: str
    markup_bps: int
    fixed_fee_cents: int
    effective_on: date
    expires_on: date | None
    active: bool
    created_by: str
    created_on: date
    note: str


_RULE_COLUMNS = (
    "id, code, from_branch_id, to_branch_id, service_kind, markup_bps,"
    " fixed_fee_cents, effective_on, expires_on, active, created_by,"
    " created_on, note"
)


def get_rule(store: Store, rule_id: int) -> TransferPriceRule:
    args = (store, TransferPriceRule, "transfer_price_rules", _RULE_COLUMNS)
    return records.get_record(*args, rule_id, "transfer price rule")


def _route_overlaps(
    store: Store, from_id: int, to_id: int, kind: str, starts: date, ends: date | None
) -> str | None:
    """Code of an active rule already covering this route window."""
    rows = store.query_all(
        "SELECT code, effective_on, expires_on FROM transfer_price_rules"
        " WHERE from_branch_id = ? AND to_branch_id = ?"
        " AND service_kind = ? AND active = 1 ORDER BY effective_on, id",
        (from_id, to_id, kind),
    )
    for row in rows:
        other_start = date.fromisoformat(str(row["effective_on"]))
        other_end = (
            date.fromisoformat(str(row["expires_on"])) if row["expires_on"] is not None else None
        )
        if ends is not None and other_start > ends:
            continue
        if other_end is not None and other_end < starts:
            continue
        return str(row["code"])
    return None


def create_rule(
    store: Store,
    *,
    actor: str,
    code: str,
    from_branch_id: int,
    to_branch_id: int,
    service_kind: str,
    markup_bps: int,
    effective_on: str,
    fixed_fee_cents: int = 0,
    expires_on: str | None = None,
    note: str | None = None,
) -> TransferPriceRule:
    """One dated markup rule for a route; windows may not overlap."""
    cleaned = require_code("code", code)
    require_choice("service_kind", service_kind, SERVICE_KINDS)
    if isinstance(markup_bps, bool) or not 0 <= markup_bps <= 10000:
        raise ValidationError("markup_bps must be between 0 and 10000")
    fee = require_cents("fixed_fee", fixed_fee_cents)
    starts = parse_date("effective_on", effective_on)
    ends = optional_date("expires_on", expires_on)
    if ends is not None and ends < starts:
        raise ValidationError("expires_on must not precede effective_on")
    if from_branch_id == to_branch_id:
        raise ValidationError("transfer pricing needs two different branches")
    with store.mutation(actor) as actor:
        require_active_branch(store, from_branch_id)
        require_active_branch(store, to_branch_id)
        clash = _route_overlaps(store, from_branch_id, to_branch_id, service_kind, starts, ends)
        if clash is not None:
            raise ConflictError(f"rule {clash} already covers this route and window")
        rule_id = records.create_coded(
            store,
            actor,
            "transfer_price_rules",
            "transfer price rule",
            "transfer_price_rule",
            cleaned,
            {
                "from_branch_id": from_branch_id,
                "to_branch_id": to_branch_id,
                "service_kind": service_kind,
                "markup_bps": markup_bps,
                "fixed_fee_cents": fee,
                "effective_on": starts.isoformat(),
                "expires_on": ends.isoformat() if ends else None,
                "created_by": actor,
                "created_on": starts.isoformat(),
                "note": optional_text("note", note),
            },
        )
    return get_rule(store, rule_id)
