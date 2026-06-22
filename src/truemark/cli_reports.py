"""Scheduling, summary and audit CLI commands."""

import argparse

from truemark import cli_common as cc
from truemark import reports, scheduling_moves, workload_balance
from truemark.cli_common import (
    add_group,
    add_leaf,
    cols,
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
        cc.producer(due_instruments, "as_of! within_days"),
        cols("instrument_id code description next_due_on days_until_due overdue"),
    )
    add_leaf(subparsers, "due", "instruments due for calibration", due, as_of=True, within_days=30)
    summary = cc.fields_handler(cc.producer(reports.lab_summary, "as_of!"))
    add_leaf(subparsers, "summary", "laboratory summary", summary, as_of=True)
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
    tables = cc.register_tables(
        schedule,
        [
            cc.table(
                "risk",
                "jobs at promised-date risk",
                cc.producer(promised_risk, "as_of! within_days"),
                "code status customer_code technician_code promised_on days_until_promised overdue",
                as_of=True,
                within_days=7,
            ),
            cc.table(
                "workload",
                "technician workload",
                cc.producer(technician_workload, "as_of! active_only"),
                "code name active open_jobs overdue_jobs unpromised_jobs next_promised_on",
                as_of=True,
                active_only=True,
            ),
            cc.table(
                "standard-impact",
                "expiring standards affecting open jobs",
                cc.producer(expiring_standard_impact, "as_of! within_days"),
                "code expires_on days_until_expiry expired open_jobs earliest_promised_on",
                as_of=True,
                within_days=30,
            ),
            cc.table(
                "escalation",
                "overdue job escalations",
                cc.producer(overdue_escalations, "as_of!"),
                "code status customer_code technician_code promised_on days_overdue level",
                as_of=True,
            ),
            cc.table(
                "forecast",
                "forward workload by week",
                cc.producer(workload_forecast, "as_of@ weeks"),
                "week_start instruments_due customers overdue_carried",
                as_of=True,
            ),
            cc.table(
                "optimise",
                "queues in backlog weeks",
                lambda store, args: list(
                    optimisation_report(store, as_of=_as_of(args).isoformat()).queues
                ),
                "technician_code open_jobs estimated_minutes"
                " weekly_capacity_minutes backlog_weeks overdue_jobs",
                as_of=True,
            ),
            cc.table(
                "moves",
                "moves that cut the deepest backlog",
                lambda store, args: list(
                    optimisation_report(store, as_of=_as_of(args).isoformat()).moves
                ),
                "job_code from_technician to_technician estimated_minutes"
                " promised_on backlog_weeks_saved",
                as_of=True,
            ),
            cc.table(
                "unassigned",
                "unassigned jobs by urgency",
                lambda store, args: list(
                    optimisation_report(store, as_of=_as_of(args).isoformat()).unassigned
                ),
                "job_code instrument_type promised_on days_to_promise suggested_technician",
                as_of=True,
            ),
            cc.table(
                "balance",
                "technician load tiers in backlog weeks",
                cc.producer(workload_balance.balance_report, "as_of@"),
                "technician_code tier open_jobs estimated_minutes"
                " weekly_capacity_minutes overdue_jobs backlog_weeks",
                as_of=True,
            ),
            cc.table(
                "rebalance-suggestions",
                "rebalance moves with before and after backlog",
                cc.producer(workload_balance.rebalance_suggestions, "as_of@ max_moves"),
                "job_code from_technician to_technician estimated_minutes"
                " source_backlog_weeks_before source_backlog_weeks_after"
                " target_backlog_weeks_before target_backlog_weeks_after",
                as_of=True,
            ),
            cc.table(
                "rebalance-moves",
                "applied rebalance moves with reasons",
                lambda store, args: workload_balance.list_rebalance_moves(
                    store, to_technician_id=args.to, **cc.page_kwargs(args)
                ),
                "id job_id from_technician_id to_technician_id moved_by"
                " moved_on reason estimated_minutes override_guard",
                paged=True,
                ids=("--to",),
            ),
        ],
    )
    tables["forecast"].add_argument("--weeks", type=int, default=8)
    tables["rebalance-suggestions"].add_argument("--max-moves", type=int, default=5)
    leaves = cc.register_leaves(
        schedule,
        [
            cc.leaf(
                "rebalance-apply",
                "move one job to another technician, guarded",
                cc.producer(
                    workload_balance.apply_rebalance,
                    "actor job_id:id to_technician_id:to moved_on:on reason:note? override_guard",
                ),
                actor=True,
                on=True,
                note=True,
                id_scoped=True,
                required_ids=("--to",),
            ),
            cc.leaf(
                "rebalance-apply-suggested",
                "apply current rebalance suggestions in order",
                cc.producer(
                    workload_balance.apply_suggestions,
                    "actor as_of@ reason:note? max_moves",
                ),
                actor=True,
                as_of=True,
                note=True,
            ),
        ],
    )
    leaves["rebalance-apply"].add_argument("--override-guard", action="store_true")
    leaves["rebalance-apply-suggested"].add_argument("--max-moves", type=int, default=5)
    _register_move_runs(schedule)
    report = add_group(subparsers, "report", "operational reports")
    register_operational(report)
    register_registers(report)
    register_analytics(report)


def _register_move_runs(
    schedule: "argparse._SubParsersAction[argparse.ArgumentParser]",
) -> None:
    """Frozen move suggestion runs: record, guarded apply, expiry."""
    cc.tables(
        schedule,
        cc.table(
            "move-runs",
            "frozen move suggestion runs",
            lambda store, args: scheduling_moves.list_move_runs(
                store, status=args.status, **cc.page_kwargs(args)
            ),
            "id code as_of expires_on status recorded_by",
            status=True,
            paged=True,
        ),
        cc.table(
            "move-lines",
            "lines of one frozen move run",
            cc.producer(scheduling_moves.list_move_lines, "run_id:id status"),
            "id job_id from_technician_id to_technician_id estimated_minutes"
            " promised_on backlog_weeks_saved status detail",
            status=True,
            id_scoped=True,
        ),
    )
    leaves = cc.register_leaves(
        schedule,
        [
            cc.leaf(
                "move-run-record",
                "freeze current move suggestions as a dated run",
                cc.producer(
                    scheduling_moves.record_move_run,
                    "actor code as_of@ valid_days max_moves note?",
                ),
                actor=True,
                as_of=True,
                note=True,
                flags=("--code",),
            ),
            cc.transition(
                "move-apply-line",
                "apply one frozen move line, guards re-checked",
                cc.producer(scheduling_moves.apply_move_line, "actor line_id:id on reason:note?"),
                note=True,
            ),
            cc.transition(
                "move-apply-run",
                "apply every pending line of a frozen move run",
                cc.producer(scheduling_moves.apply_move_run, "actor run_id:id on reason:note?"),
                note=True,
            ),
            cc.leaf(
                "move-expire",
                "expire frozen move runs past their date",
                cc.producer(scheduling_moves.expire_move_runs, "actor as_of@"),
                actor=True,
                as_of=True,
            ),
            cc.leaf(
                "move-summary",
                "frozen move run and line totals",
                cc.producer(scheduling_moves.move_run_summary, ""),
            ),
        ],
    )
    leaves["move-run-record"].add_argument("--valid-days", type=int, default=7)
    leaves["move-run-record"].add_argument("--max-moves", type=int, default=5)
