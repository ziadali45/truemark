"""Scheduling, summary and audit CLI commands."""

import argparse

from truemark import reports
from truemark.cli_common import (
    add_group,
    add_leaf,
    cols,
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
from truemark.scheduling_optimise import optimisation_report
from truemark.store import Store
from truemark.workload import workload_forecast


def _summary(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    return fields_outcome(reports.lab_summary(store, as_of=_as_of(args)))


def _audit(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    since = parse_date("from", args.start).isoformat() if args.start else None
    until = parse_date("to", args.end).isoformat() if args.end else None
    entries = store.list_audit(
        entity_type=args.entity_type,
        entity_id=args.entity_id,
        actor=args.by,
        action=args.action,
        since=since,
        until=until,
        limit=args.limit,
        offset=args.offset,
    )
    return table_outcome(entries, cols("id actor action entity_type entity_id detail"))


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    due = table_handler(
        lambda store, args: due_instruments(
            store, as_of=_as_of(args), within_days=args.within_days
        ),
        cols("instrument_id code description next_due_on days_until_due overdue"),
    )
    add_leaf(subparsers, "due", "instruments due for calibration", due, as_of=True, within_days=30)
    add_leaf(subparsers, "summary", "laboratory summary", _summary, as_of=True)
    parser = add_leaf(
        subparsers,
        "audit",
        "audit trail",
        _audit,
        ids=("--entity-id",),
        optional_flags=("--entity-type", "--by", "--action"),
    )
    parser.add_argument("--from", dest="start", help="from date YYYY-MM-DD")
    parser.add_argument("--to", dest="end", help="to date YYYY-MM-DD")
    parser.add_argument("--limit", type=int, default=100)
    parser.add_argument("--offset", type=int, default=0)
    schedule = add_group(subparsers, "schedule", "scheduling reports")
    risk = table_handler(
        lambda store, args: promised_risk(store, as_of=_as_of(args), within_days=args.within_days),
        cols("code status customer_code technician_code promised_on days_until_promised overdue"),
    )
    add_leaf(schedule, "risk", "jobs at promised-date risk", risk, as_of=True, within_days=7)
    workload = table_handler(
        lambda store, args: technician_workload(
            store, as_of=_as_of(args), active_only=args.active_only
        ),
        cols("code name active open_jobs overdue_jobs unpromised_jobs next_promised_on"),
    )
    add_leaf(schedule, "workload", "technician workload", workload, as_of=True, active_only=True)
    impact = table_handler(
        lambda store, args: expiring_standard_impact(
            store, as_of=_as_of(args), within_days=args.within_days
        ),
        cols("code expires_on days_until_expiry expired open_jobs earliest_promised_on"),
    )
    add_leaf(
        schedule,
        "standard-impact",
        "expiring standards affecting open jobs",
        impact,
        as_of=True,
        within_days=30,
    )
    escalation = table_handler(
        lambda store, args: overdue_escalations(store, as_of=_as_of(args)),
        cols("code status customer_code technician_code promised_on days_overdue level"),
    )
    add_leaf(schedule, "escalation", "overdue job escalations", escalation, as_of=True)
    forecast = table_handler(
        lambda store, args: workload_forecast(
            store, as_of=_as_of(args).isoformat(), weeks=args.weeks
        ),
        cols("week_start instruments_due customers overdue_carried"),
    )
    add_leaf(schedule, "forecast", "forward workload by week", forecast, as_of=True).add_argument(
        "--weeks", type=int, default=8
    )
    optimise = table_handler(
        lambda store, args: list(optimisation_report(store, as_of=_as_of(args).isoformat()).queues),
        cols(
            "technician_code open_jobs estimated_minutes weekly_capacity_minutes "
            "backlog_weeks overdue_jobs"
        ),
    )
    add_leaf(schedule, "optimise", "queues in backlog weeks", optimise, as_of=True)
    moves = table_handler(
        lambda store, args: list(optimisation_report(store, as_of=_as_of(args).isoformat()).moves),
        cols(
            "job_code from_technician to_technician estimated_minutes promised_on "
            "backlog_weeks_saved"
        ),
    )
    add_leaf(schedule, "moves", "moves that cut the deepest backlog", moves, as_of=True)
    unassigned = table_handler(
        lambda store, args: list(
            optimisation_report(store, as_of=_as_of(args).isoformat()).unassigned
        ),
        cols("job_code instrument_type promised_on days_to_promise suggested_technician"),
    )
    add_leaf(schedule, "unassigned", "unassigned jobs by urgency", unassigned, as_of=True)
    report = add_group(subparsers, "report", "operational reports")
    register_operational(report)
    register_registers(report)
    register_analytics(report)
