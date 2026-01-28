"""Turnaround SLA CLI commands."""

import argparse

from truemark import cli_common as cc
from truemark import sla, sla_forecast
from truemark.money import parse_cents
from truemark.sla_assess import assess_credit, credit_balance, settle_credit
from truemark.sla_credits import list_credits, set_terms


def _range(parser: argparse.ArgumentParser) -> None:
    cc.add_flags(parser, ("--since", "--until"))


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    group = cc.add_group(subparsers, "sla", "turnaround SLA analytics")
    summary = cc.fields_handler(
        lambda store, args: sla.sla_summary(store, since=args.since, until=args.until)
    )
    parser = cc.add_leaf(group, "summary", "on-time summary for a period", summary)
    _range(parser)
    technicians = cc.table_handler(
        lambda store, args: sla.sla_by_technician(store, since=args.since, until=args.until),
        ["group", "completed_jobs", "late_jobs", "on_time_percent"],
    )
    parser = cc.add_leaf(group, "technicians", "SLA by technician", technicians)
    _range(parser)
    branches = cc.table_handler(
        lambda store, args: sla.sla_by_branch(store, since=args.since, until=args.until),
        ["group", "completed_jobs", "late_jobs", "on_time_percent"],
    )
    parser = cc.add_leaf(group, "branches", "SLA by branch", branches)
    _range(parser)
    forecast = cc.table_handler(
        lambda store, args: sla.breach_forecast(store, as_of=cc.as_of_text(args)),
        ["job_code", "promised_on", "days_remaining", "status", "risk"],
    )
    cc.add_leaf(group, "forecast", "open jobs by breach risk", forecast, as_of=True)
    terms = cc.fields_handler(
        lambda store, args: set_terms(
            store,
            actor=args.actor,
            contract_id=args.contract,
            turnaround_days=args.turnaround_days,
            credit_pct_per_late_day=args.per_day_pct,
            cap_pct=args.cap_pct,
            grace_days=args.grace_days,
            agreed_on=args.on,
        )
    )
    parser = cc.add_leaf(
        group, "terms", "set contract SLA credit terms", terms, actor=True, on=True
    )
    cc.add_id_arg(parser, "--contract", required=True)
    parser.add_argument("--turnaround-days", type=int, required=True)
    cc.add_flags(parser, ("--per-day-pct", "--cap-pct"))
    parser.add_argument("--grace-days", type=int, default=0)
    assess = cc.fields_handler(
        lambda store, args: assess_credit(
            store,
            actor=args.actor,
            code=args.code,
            contract_id=args.contract,
            period_start=args.since,
            period_end=args.until,
            period_value_cents=parse_cents("period_value", args.period_value),
            assessed_on=args.on,
        )
    )
    parser = cc.add_leaf(
        group, "assess-credit", "assess a period SLA credit", assess, actor=True, on=True
    )
    cc.add_flags(parser, ("--code", "--period-value"))
    cc.add_id_arg(parser, "--contract", required=True)
    _range(parser)
    credits = cc.table_handler(
        lambda store, args: list_credits(
            store, contract_id=args.contract, status=args.status, **cc.page_kwargs(args)
        ),
        cc.cols("id code contract_id period_start period_end late_jobs credit_cents status"),
    )
    parser = cc.add_list_leaf(group, "list SLA credits", credits, status=True)
    cc.add_id_arg(parser, "--contract")
    parser = cc.add_transition_leaf(
        group,
        "settle-credit",
        "issue, apply or waive a credit",
        lambda store, args: settle_credit(
            store, actor=args.actor, credit_id=args.id, status=args.status
        ),
        on=False,
    )
    cc.add_flags(parser, ("--status",))
    balance = cc.fields_handler(lambda store, args: credit_balance(store, args.id))
    cc.add_id_leaf(group, "credit-balance", "credit totals for a contract", balance)
    _register_forecast(group)


def _register_forecast(group: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    """Breach projection leaves: report, rollup, snapshot, accuracy."""
    cc.register_tables(
        group,
        [
            cc.table(
                "breach-projection",
                "projected completion and breach risk per open job",
                lambda store, args: sla_forecast.job_projections(store, as_of=cc.as_of_text(args)),
                "job_code customer_code status promised_on queue_position"
                " expected_days projected_on projected_p90_on"
                " projected_late_days risk",
                as_of=True,
            ),
            cc.table(
                "customer-risk",
                "breach risk rolled up per customer",
                lambda store, args: sla_forecast.customer_risk(store, as_of=cc.as_of_text(args)),
                "customer_code open_jobs breached_jobs critical_jobs"
                " watch_jobs worst_risk earliest_promised_on"
                " max_projected_late_days",
                as_of=True,
            ),
            cc.table(
                "forecast-runs",
                "frozen breach forecast snapshots",
                lambda store, args: sla_forecast.list_forecast_runs(store, **cc.page_kwargs(args)),
                "id code as_of recorded_by open_jobs critical_jobs note",
                paged=True,
            ),
        ],
    )
    cc.register_leaves(
        group,
        [
            cc.leaf(
                "forecast-record",
                "freeze today's breach projections as a snapshot",
                cc.producer(sla_forecast.record_forecast, "actor code as_of:on note?"),
                actor=True,
                on=True,
                note=True,
                flags=("--code",),
            )
        ],
    )
    cc.register_tables(
        group,
        [
            cc.table(
                "forecast-lines",
                "frozen projection lines of one snapshot",
                lambda store, args: sla_forecast.forecast_lines(store, args.id),
                "id job_id customer_code promised_on projected_on"
                " projected_p90_on risk queue_position expected_days",
            )
        ],
        id_scoped=True,
    )
    cc.register_leaves(
        group,
        [
            cc.leaf(
                "forecast-accuracy",
                "score a frozen forecast against completed jobs",
                lambda store, args: sla_forecast.forecast_accuracy(store, args.id),
            )
        ],
        id_scoped=True,
    )
