"""Scheduling, summary and audit CLI commands."""

import argparse

from truemark import reports
from truemark.cli_common import add_as_of as _add_as_of
from truemark.cli_common import (
    add_group,
    add_leaf,
    fields_outcome,
    table_handler,
    table_outcome,
)
from truemark.cli_common import as_of_date as _as_of
from truemark.cli_reports_ops import register_analytics, register_operational, register_registers
from truemark.dates import parse_date
from truemark.scheduling import (
    due_instruments,
    expiring_standard_impact,
    overdue_escalations,
    promised_risk,
    technician_workload,
)
from truemark.store import Store
from truemark.workload import workload_forecast


def _summary(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    return fields_outcome(reports.lab_summary(store, as_of=_as_of(args)))


def _audit(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    entries = store.list_audit(
        entity_type=args.entity_type,
        entity_id=args.entity_id,
        actor=args.by,
        action=args.action,
        since=parse_date("from", args.start).isoformat() if args.start else None,
        until=parse_date("to", args.end).isoformat() if args.end else None,
        limit=args.limit,
        offset=args.offset,
    )
    return table_outcome(entries, ["id", "actor", "action", "entity_type", "entity_id", "detail"])


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    due = table_handler(
        lambda store, args: due_instruments(
            store, as_of=_as_of(args), within_days=args.within_days
        ),
        ["instrument_id", "code", "description", "next_due_on", "days_until_due", "overdue"],
    )
    parser = _add_as_of(add_leaf(subparsers, "due", "instruments due for calibration", due))
    parser.add_argument("--within-days", type=int, default=30)
    _add_as_of(add_leaf(subparsers, "summary", "laboratory summary", _summary))
    parser = add_leaf(subparsers, "audit", "audit trail", _audit)
    parser.add_argument("--entity-type")
    parser.add_argument("--entity-id", type=int)
    parser.add_argument("--by", help="only this actor")
    parser.add_argument("--action", help="only this action, e.g. job.completed")
    parser.add_argument("--from", dest="start", help="from date YYYY-MM-DD")
    parser.add_argument("--to", dest="end", help="to date YYYY-MM-DD")
    parser.add_argument("--limit", type=int, default=100)
    parser.add_argument("--offset", type=int, default=0)
    schedule = add_group(subparsers, "schedule", "scheduling reports")
    risk = table_handler(
        lambda store, args: promised_risk(store, as_of=_as_of(args), within_days=args.within_days),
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
    parser = _add_as_of(add_leaf(schedule, "risk", "jobs at promised-date risk", risk))
    parser.add_argument("--within-days", type=int, default=7)
    workload = table_handler(
        lambda store, args: technician_workload(
            store, as_of=_as_of(args), active_only=args.active_only
        ),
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
    parser = _add_as_of(add_leaf(schedule, "workload", "technician workload", workload))
    parser.add_argument("--active-only", action="store_true")
    impact = table_handler(
        lambda store, args: expiring_standard_impact(
            store, as_of=_as_of(args), within_days=args.within_days
        ),
        ["code", "expires_on", "days_until_expiry", "expired", "open_jobs", "earliest_promised_on"],
    )
    parser = _add_as_of(
        add_leaf(schedule, "standard-impact", "expiring standards affecting open jobs", impact)
    )
    parser.add_argument("--within-days", type=int, default=30)
    escalation = table_handler(
        lambda store, args: overdue_escalations(store, as_of=_as_of(args)),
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
    _add_as_of(add_leaf(schedule, "escalation", "overdue job escalations", escalation))
    forecast = table_handler(
        lambda store, args: workload_forecast(
            store, as_of=_as_of(args).isoformat(), weeks=args.weeks
        ),
        ["week_start", "instruments_due", "customers", "overdue_carried"],
    )
    parser = _add_as_of(add_leaf(schedule, "forecast", "forward workload by week", forecast))
    parser.add_argument("--weeks", type=int, default=8)
    report = add_group(subparsers, "report", "operational reports")
    register_operational(report)
    register_registers(report)
    register_analytics(report)
