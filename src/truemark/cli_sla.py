"""Turnaround SLA CLI commands.

Every leaf is declared as a spec row: period reports, contract
credit terms and settlement, and the breach-projection snapshot
loop. Parsers that need extra typed arguments (contract id,
turnaround days) get them from the returned parser map.
"""

import argparse

from truemark import cli_common as cc
from truemark import sla, sla_forecast
from truemark.money import parse_cents
from truemark.sla_assess import assess_credit, credit_balance, settle_credit
from truemark.sla_credits import list_credits, set_terms

_BREAKDOWN_COLUMNS = "group completed_jobs late_jobs on_time_percent"


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    group = cc.add_group(subparsers, "sla", "turnaround SLA analytics")
    tables = cc.register_tables(
        group,
        [
            cc.table(
                "technicians",
                "SLA by technician",
                lambda store, args: sla.sla_by_technician(
                    store, since=args.since, until=args.until
                ),
                _BREAKDOWN_COLUMNS,
            ),
            cc.table(
                "branches",
                "SLA by branch",
                lambda store, args: sla.sla_by_branch(store, since=args.since, until=args.until),
                _BREAKDOWN_COLUMNS,
            ),
            cc.table(
                "forecast",
                "open jobs by breach risk",
                lambda store, args: sla.breach_forecast(store, as_of=cc.as_of_text(args)),
                "job_code promised_on days_remaining status risk",
                as_of=True,
            ),
            cc.table(
                "list",
                "list SLA credits",
                lambda store, args: list_credits(
                    store, contract_id=args.contract, status=args.status, **cc.page_kwargs(args)
                ),
                "id code contract_id period_start period_end late_jobs credit_cents status",
                status=True,
                paged=True,
            ),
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
            cc.table(
                "forecast-lines",
                "frozen projection lines of one snapshot",
                lambda store, args: sla_forecast.forecast_lines(store, args.id),
                "id job_id customer_code promised_on projected_on"
                " projected_p90_on risk queue_position expected_days",
                id_scoped=True,
            ),
        ],
    )
    leaves = cc.register_leaves(
        group,
        [
            cc.leaf(
                "summary",
                "on-time summary for a period",
                lambda store, args: sla.sla_summary(store, since=args.since, until=args.until),
            ),
            cc.leaf(
                "terms",
                "set contract SLA credit terms",
                lambda store, args: set_terms(
                    store,
                    actor=args.actor,
                    contract_id=args.contract,
                    turnaround_days=args.turnaround_days,
                    credit_pct_per_late_day=args.per_day_pct,
                    cap_pct=args.cap_pct,
                    grace_days=args.grace_days,
                    agreed_on=args.on,
                ),
                actor=True,
                on=True,
                flags=("--per-day-pct", "--cap-pct"),
            ),
            cc.leaf(
                "assess-credit",
                "assess a period SLA credit",
                lambda store, args: assess_credit(
                    store,
                    actor=args.actor,
                    code=args.code,
                    contract_id=args.contract,
                    period_start=args.since,
                    period_end=args.until,
                    period_value_cents=parse_cents("period_value", args.period_value),
                    assessed_on=args.on,
                ),
                actor=True,
                on=True,
                flags=("--code", "--period-value"),
            ),
            cc.leaf(
                "settle-credit",
                "issue, apply or waive a credit",
                lambda store, args: settle_credit(
                    store, actor=args.actor, credit_id=args.id, status=args.status
                ),
                actor=True,
                id_scoped=True,
                flags=("--status",),
            ),
            cc.leaf(
                "credit-balance",
                "credit totals for a contract",
                lambda store, args: credit_balance(store, args.id),
                id_scoped=True,
            ),
            cc.leaf(
                "forecast-record",
                "freeze today's breach projections as a snapshot",
                cc.producer(sla_forecast.record_forecast, "actor code as_of:on note?"),
                actor=True,
                on=True,
                note=True,
                flags=("--code",),
            ),
            cc.leaf(
                "forecast-accuracy",
                "score a frozen forecast against completed jobs",
                lambda store, args: sla_forecast.forecast_accuracy(store, args.id),
                id_scoped=True,
            ),
        ],
    )
    for verb in ("summary", "assess-credit"):
        cc.add_flags(leaves[verb], ("--since", "--until"))
    for verb in ("technicians", "branches"):
        cc.add_flags(tables[verb], ("--since", "--until"))
    cc.add_id_arg(leaves["terms"], "--contract", required=True)
    leaves["terms"].add_argument("--turnaround-days", type=int, required=True)
    leaves["terms"].add_argument("--grace-days", type=int, default=0)
    cc.add_id_arg(leaves["assess-credit"], "--contract", required=True)
    cc.add_id_arg(tables["list"], "--contract")
