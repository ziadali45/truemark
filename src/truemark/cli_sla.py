"""Turnaround SLA CLI commands.

Every leaf is declared as a spec row: period reports, contract
credit terms and settlement, and the breach-projection snapshot
loop. Parsers that need extra typed arguments (contract id,
turnaround days) get them from the returned parser map.
"""

import argparse

from truemark import cli_common as cc
from truemark import sla, sla_forecast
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
                cc.producer(sla.sla_by_technician, "since until"),
                _BREAKDOWN_COLUMNS,
            ),
            cc.table(
                "branches",
                "SLA by branch",
                cc.producer(sla.sla_by_branch, "since until"),
                _BREAKDOWN_COLUMNS,
            ),
            cc.table(
                "forecast",
                "open jobs by breach risk",
                cc.producer(sla.breach_forecast, "as_of@"),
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
                cc.producer(sla_forecast.job_projections, "as_of@"),
                "job_code customer_code status promised_on queue_position"
                " expected_days projected_on projected_p90_on"
                " projected_late_days risk",
                as_of=True,
            ),
            cc.table(
                "customer-risk",
                "breach risk rolled up per customer",
                cc.producer(sla_forecast.customer_risk, "as_of@"),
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
                cc.producer(sla_forecast.forecast_lines, "run_id:id"),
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
                cc.producer(sla.sla_summary, "since until"),
            ),
            cc.leaf(
                "terms",
                "set contract SLA credit terms",
                cc.producer(
                    set_terms,
                    "actor contract_id:contract turnaround_days"
                    " credit_pct_per_late_day:per_day_pct cap_pct grace_days agreed_on:on",
                ),
                actor=True,
                on=True,
                flags=("--per-day-pct", "--cap-pct"),
            ),
            cc.leaf(
                "assess-credit",
                "assess a period SLA credit",
                cc.producer(
                    assess_credit,
                    "actor code contract_id:contract period_start:since period_end:until"
                    " period_value_cents:period_value$ assessed_on:on",
                ),
                actor=True,
                on=True,
                flags=("--code", "--period-value"),
            ),
            cc.leaf(
                "settle-credit",
                "issue, apply or waive a credit",
                cc.producer(settle_credit, "actor credit_id:id status"),
                actor=True,
                id_scoped=True,
                flags=("--status",),
            ),
            cc.leaf(
                "credit-balance",
                "credit totals for a contract",
                cc.producer(credit_balance, "contract_id:id"),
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
                cc.producer(sla_forecast.forecast_accuracy, "run_id:id"),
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
