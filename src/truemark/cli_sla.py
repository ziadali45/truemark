"""Turnaround SLA CLI commands."""

import argparse

from truemark import cli_common as cc
from truemark import sla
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
    parser = cc.add_leaf(group, "forecast", "open jobs by breach risk", forecast)
    cc.add_as_of(parser)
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
    parser = cc.add_leaf(group, "terms", "set contract SLA credit terms", terms, actor=True)
    cc.add_id_arg(parser, "--contract", required=True)
    parser.add_argument("--turnaround-days", type=int, required=True)
    cc.add_flags(parser, ("--per-day-pct", "--cap-pct"))
    parser.add_argument("--grace-days", type=int, default=0)
    cc.add_on(parser)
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
    parser = cc.add_leaf(group, "assess-credit", "assess a period SLA credit", assess, actor=True)
    cc.add_flags(parser, ("--code", "--period-value"))
    cc.add_id_arg(parser, "--contract", required=True)
    _range(parser)
    cc.add_on(parser)
    credits = cc.table_handler(
        lambda store, args: list_credits(
            store, contract_id=args.contract, status=args.status, **cc.page_kwargs(args)
        ),
        cc.cols("id code contract_id period_start period_end late_jobs credit_cents status"),
    )
    parser = cc.add_list_leaf(group, "list SLA credits", credits)
    cc.add_id_arg(parser, "--contract")
    cc.add_status_filter(parser)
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
