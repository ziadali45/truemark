"""Turnaround SLA CLI commands."""

import argparse

from truemark import cli_common as cc
from truemark import sla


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
