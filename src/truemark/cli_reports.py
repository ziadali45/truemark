"""Scheduling, summary and audit CLI commands."""

import argparse
from datetime import date
from typing import Any

from truemark.cli_common import add_group, add_leaf, fields_outcome, table_outcome
from truemark.dates import parse_date
from truemark.reports import (
    lab_summary,
    revenue_by_customer,
    revenue_by_period,
    standard_usage,
)
from truemark.scheduling import (
    due_instruments,
    expiring_standard_impact,
    overdue_escalations,
    promised_risk,
    technician_workload,
)
from truemark.store import Store


def _as_of(args: argparse.Namespace) -> date:
    return parse_date("as_of", args.as_of) if args.as_of else date.today()


def _due(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    items = due_instruments(store, as_of=_as_of(args), within_days=args.within_days)
    return table_outcome(
        items,
        ["instrument_id", "code", "description", "next_due_on", "days_until_due", "overdue"],
    )


def _summary(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    return fields_outcome(lab_summary(store, as_of=_as_of(args)))


def _audit(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    entries = store.list_audit(
        entity_type=args.entity_type, entity_id=args.entity_id, limit=args.limit
    )
    return table_outcome(entries, ["id", "actor", "action", "entity_type", "entity_id", "detail"])


def _risk(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    items = promised_risk(store, as_of=_as_of(args), within_days=args.within_days)
    return table_outcome(
        items,
        [
            "code",
            "status",
            "customer_code",
            "technician_code",
            "promised_on",
            "days_until_promised",
            "overdue",
        ],
    )


def _workload(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    items = technician_workload(store, as_of=_as_of(args), active_only=args.active_only)
    return table_outcome(
        items,
        [
            "code",
            "name",
            "active",
            "open_jobs",
            "overdue_jobs",
            "unpromised_jobs",
            "next_promised_on",
        ],
    )


def _standard_impact(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    items = expiring_standard_impact(store, as_of=_as_of(args), within_days=args.within_days)
    return table_outcome(
        items,
        ["code", "expires_on", "days_until_expiry", "expired", "open_jobs", "earliest_promised_on"],
    )


def _escalation(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    items = overdue_escalations(store, as_of=_as_of(args))
    return table_outcome(
        items,
        [
            "code",
            "status",
            "customer_code",
            "technician_code",
            "promised_on",
            "days_overdue",
            "level",
        ],
    )


def _revenue(store: Store, args: argparse.Namespace, *, by_customer: bool) -> tuple[object, str]:
    start = parse_date("from", args.start)
    end = parse_date("to", args.end)
    items: list[Any]
    if by_customer:
        items = revenue_by_customer(store, start=start, end=end)
        first = "customer_code"
    else:
        items = revenue_by_period(store, start=start, end=end)
        first = "period"
    return table_outcome(
        items, [first, "invoices", "revenue_cents", "outstanding_cents", "paid_cents"]
    )


def _revenue_customer(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    return _revenue(store, args, by_customer=True)


def _revenue_period(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    return _revenue(store, args, by_customer=False)


def _standard_usage(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    del args
    return table_outcome(
        standard_usage(store),
        [
            "code",
            "active",
            "expires_on",
            "jobs",
            "open_jobs",
            "completed_jobs",
            "certificates",
            "last_used_on",
        ],
    )


def _add_as_of(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--as-of", help="YYYY-MM-DD (default today)")


def _add_range(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--from", dest="start", required=True, help="YYYY-MM-DD")
    parser.add_argument("--to", dest="end", required=True, help="YYYY-MM-DD")


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    parser = add_leaf(subparsers, "due", "instruments due for calibration", _due)
    _add_as_of(parser)
    parser.add_argument("--within-days", type=int, default=30)
    parser = add_leaf(subparsers, "summary", "laboratory summary", _summary)
    _add_as_of(parser)
    parser = add_leaf(subparsers, "audit", "audit trail", _audit)
    parser.add_argument("--entity-type")
    parser.add_argument("--entity-id", type=int)
    parser.add_argument("--limit", type=int, default=100)
    schedule = add_group(subparsers, "schedule", "scheduling reports")
    parser = add_leaf(schedule, "risk", "jobs at promised-date risk", _risk)
    _add_as_of(parser)
    parser.add_argument("--within-days", type=int, default=7)
    parser = add_leaf(schedule, "workload", "technician workload", _workload)
    _add_as_of(parser)
    parser.add_argument("--active-only", action="store_true")
    parser = add_leaf(
        schedule, "standard-impact", "expiring standards affecting open jobs", _standard_impact
    )
    _add_as_of(parser)
    parser.add_argument("--within-days", type=int, default=30)
    parser = add_leaf(schedule, "escalation", "overdue job escalations", _escalation)
    _add_as_of(parser)
    report = add_group(subparsers, "report", "operational reports")
    parser = add_leaf(report, "revenue-customer", "revenue by customer", _revenue_customer)
    _add_range(parser)
    parser = add_leaf(report, "revenue-period", "revenue by month", _revenue_period)
    _add_range(parser)
    add_leaf(report, "standard-usage", "work supported by each reference standard", _standard_usage)
