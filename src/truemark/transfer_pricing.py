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
from truemark.errors import BlockedError, ConflictError, ValidationError
from truemark.jobs import get_job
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


def list_rules(
    store: Store,
    *,
    service_kind: str | None = None,
    active_only: bool = False,
    limit: int | None = None,
    offset: int = 0,
) -> list[TransferPriceRule]:
    if service_kind is not None:
        require_choice("service_kind", service_kind, SERVICE_KINDS)
    filters = [("service_kind", service_kind), ("active", 1 if active_only else None)]
    args = (store, TransferPriceRule, "transfer_price_rules", _RULE_COLUMNS)
    return records.list_filtered(*args, filters, "effective_on, code", (limit, offset))


def deactivate_rule(store: Store, *, actor: str, rule_id: int) -> TransferPriceRule:
    """Retire a rule; charges already priced under it keep their snapshot."""
    with store.mutation(actor) as actor:
        rule = get_rule(store, rule_id)
        records.flip_active(
            store,
            actor=actor,
            table="transfer_price_rules",
            entity_type="transfer_price_rule",
            entity_id=rule_id,
            code=rule.code,
            current=rule.active,
            active=False,
            action="transfer_price_rule.deactivate",
        )
    return get_rule(store, rule_id)


def applicable_rule(
    store: Store, *, from_branch_id: int, to_branch_id: int, service_kind: str, on: str
) -> TransferPriceRule:
    """The active rule covering a route on a day, or a refusal."""
    require_choice("service_kind", service_kind, SERVICE_KINDS)
    day = parse_date("on", on)
    row = store.query_one(
        "SELECT id FROM transfer_price_rules WHERE from_branch_id = ?"
        " AND to_branch_id = ? AND service_kind = ? AND active = 1"
        " AND effective_on <= ? AND (expires_on IS NULL OR expires_on >= ?)"
        " ORDER BY effective_on DESC, id DESC",
        (from_branch_id, to_branch_id, service_kind, day.isoformat(), day.isoformat()),
    )
    if row is None:
        raise BlockedError(f"no transfer price rule for {service_kind} on {day.isoformat()}")
    return get_rule(store, int(row["id"]))


class ChargeQuote(NamedTuple):
    rule_code: str
    base_cents: int
    markup_cents: int
    fee_cents: int
    total_cents: int


def quote_charge(rule: TransferPriceRule, base_cents: int) -> ChargeQuote:
    """Price a base cost: markup rounded half-up, then the fixed fee."""
    base = require_cents("base", base_cents)
    markup = (base * rule.markup_bps + 5000) // 10000
    total = base + markup + rule.fixed_fee_cents
    return ChargeQuote(rule.code, base, markup, rule.fixed_fee_cents, total)


class TransferCharge(NamedTuple):
    id: int
    code: str
    rule_id: int
    job_id: int | None
    from_branch_id: int
    to_branch_id: int
    service_kind: str
    base_cents: int
    markup_cents: int
    fee_cents: int
    total_cents: int
    status: str
    charged_on: date
    settled_by: str
    settled_on: date | None
    note: str


_CHARGE_COLUMNS = (
    "id, code, rule_id, job_id, from_branch_id, to_branch_id,"
    " service_kind, base_cents, markup_cents, fee_cents, total_cents,"
    " status, charged_on, settled_by, settled_on, note"
)


def get_charge(store: Store, charge_id: int) -> TransferCharge:
    args = (store, TransferCharge, "transfer_charges", _CHARGE_COLUMNS)
    return records.get_record(*args, charge_id, "transfer charge")


def record_charge(
    store: Store,
    *,
    actor: str,
    code: str,
    from_branch_id: int,
    to_branch_id: int,
    service_kind: str,
    base_cents: int,
    charged_on: str,
    job_id: int | None = None,
    note: str | None = None,
) -> TransferCharge:
    """Issue one inter-branch charge under the rule in force that day.

    A job may carry only one live charge: re-pricing means waiving
    the old charge first, so the ledger never double-counts a job.
    """
    cleaned = require_code("code", code)
    day = parse_date("charged_on", charged_on)
    with store.mutation(actor) as actor:
        rule = applicable_rule(
            store,
            from_branch_id=from_branch_id,
            to_branch_id=to_branch_id,
            service_kind=service_kind,
            on=day.isoformat(),
        )
        if job_id is not None:
            get_job(store, job_id)
            live = records.count_where(
                store,
                "SELECT COUNT(*) FROM transfer_charges WHERE job_id = ? AND status <> 'waived'",
                (job_id,),
            )
            if live:
                raise ConflictError(f"job {job_id} already has a transfer charge")
        quote = quote_charge(rule, base_cents)
        charge_id = records.create_coded(
            store,
            actor,
            "transfer_charges",
            "transfer charge",
            "transfer_charge",
            cleaned,
            {
                "rule_id": rule.id,
                "job_id": job_id,
                "from_branch_id": from_branch_id,
                "to_branch_id": to_branch_id,
                "service_kind": service_kind,
                "base_cents": quote.base_cents,
                "markup_cents": quote.markup_cents,
                "fee_cents": quote.fee_cents,
                "total_cents": quote.total_cents,
                "charged_on": day.isoformat(),
                "note": optional_text("note", note),
            },
            audit_detail=f"{cleaned}:{rule.code}:{quote.total_cents}",
        )
    return get_charge(store, charge_id)


def list_charges(
    store: Store,
    *,
    status: str | None = None,
    from_branch_id: int | None = None,
    to_branch_id: int | None = None,
    limit: int | None = None,
    offset: int = 0,
) -> list[TransferCharge]:
    records.validate_status("transfer charge", status, CHARGE_STATUSES)
    filters = [
        ("status", status),
        ("from_branch_id", from_branch_id),
        ("to_branch_id", to_branch_id),
    ]
    args = (store, TransferCharge, "transfer_charges", _CHARGE_COLUMNS)
    return records.list_filtered(*args, filters, "charged_on, code", (limit, offset))


def _close_charge(
    store: Store, actor: str, charge_id: int, on: str, outcome: str
) -> TransferCharge:
    day = parse_date("on", on)
    with store.mutation(actor) as actor:
        charge = get_charge(store, charge_id)
        records.require_status("transfer charge", charge.code, charge.status, "issued")
        if day < charge.charged_on:
            raise ValidationError("closing date is before charged_on")
        fields: dict[str, object] = {
            "status": outcome,
            "settled_by": actor,
            "settled_on": day.isoformat(),
        }
        records.update_fields(store, "transfer_charges", charge_id, fields)
        detail = f"{charge.code}:{charge.total_cents}"
        records.audit_change(
            store, actor, f"transfer_charge.{outcome}", "transfer_charge", charge_id, detail
        )
    return get_charge(store, charge_id)


def settle_charge(store: Store, *, actor: str, charge_id: int, on: str) -> TransferCharge:
    """Mark an issued charge settled between the two branches."""
    return _close_charge(store, actor, charge_id, on, "settled")


def waive_charge(store: Store, *, actor: str, charge_id: int, on: str) -> TransferCharge:
    """Waive an issued charge, freeing its job for a corrected charge."""
    return _close_charge(store, actor, charge_id, on, "waived")


class SettlementLine(NamedTuple):
    from_branch_code: str
    to_branch_code: str
    charges: int
    issued_cents: int
    settled_cents: int
    waived_cents: int
    outstanding_cents: int


def settlement_report(store: Store, *, starts_on: str, ends_on: str) -> list[SettlementLine]:
    """Per-route totals for charges issued inside the period.

    Outstanding is issued money not yet settled or waived, the
    figure the two branch managers reconcile at period end.
    """
    starts = parse_date("starts_on", starts_on)
    ends = parse_date("ends_on", ends_on)
    if ends < starts:
        raise ValidationError("ends_on must not precede starts_on")
    rows = store.query_all(
        "SELECT f.code AS from_code, t.code AS to_code, c.status,"
        " COUNT(*) AS charges, COALESCE(SUM(c.total_cents), 0) AS cents"
        " FROM transfer_charges c"
        " JOIN branches f ON f.id = c.from_branch_id"
        " JOIN branches t ON t.id = c.to_branch_id"
        " WHERE c.charged_on BETWEEN ? AND ?"
        " GROUP BY f.code, t.code, c.status ORDER BY f.code, t.code",
        (starts.isoformat(), ends.isoformat()),
    )
    routes: dict[tuple[str, str], dict[str, int]] = {}
    for row in rows:
        key = (str(row["from_code"]), str(row["to_code"]))
        bucket = routes.setdefault(key, {"charges": 0, "issued": 0, "settled": 0, "waived": 0})
        bucket["charges"] += int(row["charges"])
        bucket[str(row["status"])] += int(row["cents"])
    lines: list[SettlementLine] = []
    for (from_code, to_code), bucket in sorted(routes.items()):
        lines.append(
            SettlementLine(
                from_branch_code=from_code,
                to_branch_code=to_code,
                charges=bucket["charges"],
                issued_cents=bucket["issued"],
                settled_cents=bucket["settled"],
                waived_cents=bucket["waived"],
                outstanding_cents=bucket["issued"],
            )
        )
    return lines


class RouteNet(NamedTuple):
    branch_a_code: str
    branch_b_code: str
    a_owes_b_cents: int
    b_owes_a_cents: int
    net_cents: int
    net_payer_code: str


def route_nets(store: Store, *, starts_on: str, ends_on: str) -> list[RouteNet]:
    """Outstanding money netted per branch pair for the period.

    Only issued charges count: settled money already moved and
    waived money never will. The net payer is the branch whose
    outstanding charges exceed the reverse direction.
    """
    outstanding: dict[tuple[str, str], int] = {}
    for line in settlement_report(store, starts_on=starts_on, ends_on=ends_on):
        key = (line.from_branch_code, line.to_branch_code)
        outstanding[key] = outstanding.get(key, 0) + line.outstanding_cents
    pairs = {tuple(sorted(key)) for key in outstanding}
    nets: list[RouteNet] = []
    for branch_a, branch_b in sorted(pairs):
        # A charge from X to Y is Y owing X for work X performed.
        a_owes = outstanding.get((branch_b, branch_a), 0)
        b_owes = outstanding.get((branch_a, branch_b), 0)
        if a_owes == b_owes:
            payer = ""
        elif a_owes > b_owes:
            payer = branch_a
        else:
            payer = branch_b
        nets.append(
            RouteNet(
                branch_a_code=branch_a,
                branch_b_code=branch_b,
                a_owes_b_cents=a_owes,
                b_owes_a_cents=b_owes,
                net_cents=abs(a_owes - b_owes),
                net_payer_code=payer,
            )
        )
    return nets
