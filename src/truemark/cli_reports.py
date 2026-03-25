"""Scheduling, summary and audit CLI commands."""

import argparse

from truemark import cli_common as cc
from truemark import reports, scheduling_moves, workload_balance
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
    tables = cc.register_tables(
        schedule,
        [
            cc.table(
                "risk",
                "jobs at promised-date risk",
                lambda store, args: promised_risk(
                    store, as_of=_as_of(args), within_days=args.within_days
                ),
                "code status customer_code technician_code promised_on days_until_promised overdue",
                as_of=True,
                within_days=7,
            ),
            cc.table(
                "workload",
                "technician workload",
                lambda store, args: technician_workload(
                    store, as_of=_as_of(args), active_only=args.active_only
                ),
                "code name active open_jobs overdue_jobs unpromised_jobs next_promised_on",
                as_of=True,
                active_only=True,
            ),
            cc.table(
                "standard-impact",
                "expiring standards affecting open jobs",
                lambda store, args: expiring_standard_impact(
                    store, as_of=_as_of(args), within_days=args.within_days
                ),
                "code expires_on days_until_expiry expired open_jobs earliest_promised_on",
                as_of=True,
                within_days=30,
            ),
            cc.table(
                "escalation",
                "overdue job escalations",
                lambda store, args: overdue_escalations(store, as_of=_as_of(args)),
                "code status customer_code technician_code promised_on days_overdue level",
                as_of=True,
            ),
            cc.table(
                "forecast",
                "forward workload by week",
                lambda store, args: workload_forecast(
                    store, as_of=_as_of(args).isoformat(), weeks=args.weeks
                ),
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
                lambda store, args: workload_balance.balance_report(
                    store, as_of=cc.as_of_text(args)
                ),
                "technician_code tier open_jobs estimated_minutes"
                " weekly_capacity_minutes overdue_jobs backlog_weeks",
                as_of=True,
            ),
            cc.table(
                "rebalance-suggestions",
                "rebalance moves with before and after backlog",
                lambda store, args: workload_balance.rebalance_suggestions(
                    store, as_of=cc.as_of_text(args), max_moves=args.max_moves
                ),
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
                lambda store, args: workload_balance.apply_rebalance(
                    store,
                    actor=args.actor,
                    job_id=args.id,
                    to_technician_id=args.to,
                    moved_on=args.on,
                    reason=args.note or "",
                    override_guard=args.override_guard,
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
                lambda store, args: workload_balance.apply_suggestions(
                    store,
                    actor=args.actor,
                    as_of=cc.as_of_text(args),
                    reason=args.note or "",
                    max_moves=args.max_moves,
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
            lambda store, args: scheduling_moves.list_move_lines(
                store, args.id, status=args.status
            ),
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
                lambda store, args: scheduling_moves.record_move_run(
                    store,
                    actor=args.actor,
                    code=args.code,
                    as_of=cc.as_of_text(args),
                    valid_days=args.valid_days,
                    max_moves=args.max_moves,
                    note=args.note or "",
                ),
                actor=True,
                as_of=True,
                note=True,
                flags=("--code",),
            ),
            cc.leaf(
                "move-apply-line",
                "apply one frozen move line, guards re-checked",
                lambda store, args: scheduling_moves.apply_move_line(
                    store,
                    actor=args.actor,
                    line_id=args.id,
                    on=args.on,
                    reason=args.note or "",
                ),
                actor=True,
                on=True,
                note=True,
                id_scoped=True,
            ),
            cc.leaf(
                "move-apply-run",
                "apply every pending line of a frozen move run",
                lambda store, args: scheduling_moves.apply_move_run(
                    store,
                    actor=args.actor,
                    run_id=args.id,
                    on=args.on,
                    reason=args.note or "",
                ),
                actor=True,
                on=True,
                note=True,
                id_scoped=True,
            ),
            cc.leaf(
                "move-expire",
                "expire frozen move runs past their date",
                lambda store, args: scheduling_moves.expire_move_runs(
                    store, actor=args.actor, as_of=cc.as_of_text(args)
                ),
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
