"""Operational report commands: revenue, registers and activity.

Split from cli_reports at the report-group seam; cli_reports keeps
the due/summary/audit leaves and the schedule group, this module
registers the ``report`` group leaves. Behaviour is unchanged.
"""

import argparse
from typing import Any

from truemark import reports
from truemark.cli_common import (
    add_as_of,
    add_date_range,
    add_leaf,
    as_of_date,
    date_range,
    table_handler,
    table_outcome,
)
from truemark.store import Store


def _revenue(store: Store, args: argparse.Namespace, *, by_customer: bool) -> tuple[object, str]:
    start, end = date_range(args)
    items: list[Any]
    if by_customer:
        items = reports.revenue_by_customer(store, start=start, end=end)
        first = "customer_code"
    else:
        items = reports.revenue_by_period(store, start=start, end=end)
        first = "period"
    return table_outcome(
        items, [first, "invoices", "revenue_cents", "outstanding_cents", "paid_cents"]
    )


def register_operational(
    report: "argparse._SubParsersAction[argparse.ArgumentParser]",
) -> None:
    parser = add_leaf(
        report,
        "revenue-customer",
        "revenue by customer",
        lambda store, args: _revenue(store, args, by_customer=True),
    )
    add_date_range(parser)
    parser = add_leaf(
        report,
        "revenue-period",
        "revenue by month",
        lambda store, args: _revenue(store, args, by_customer=False),
    )
    add_date_range(parser)
    usage = table_handler(
        lambda store, args: reports.standard_usage(store),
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
    add_leaf(report, "standard-usage", "work supported by each reference standard", usage)
    technicians = table_handler(
        lambda store, args: reports.technician_performance(store),
        [
            "code",
            "completed_jobs",
            "average_turnaround_days",
            "certificates_pass",
            "certificates_fail",
            "certificates_indeterminate",
            "pass_rate_percent",
        ],
    )
    add_leaf(report, "technicians", "technician performance", technicians)
    customers = table_handler(
        lambda store, args: reports.customer_activity(store, as_of=as_of_date(args)),
        [
            "code",
            "active",
            "instruments",
            "overdue_instruments",
            "open_jobs",
            "completed_jobs",
            "certificates",
            "outstanding_cents",
        ],
    )
    add_as_of(add_leaf(report, "customers", "customer activity", customers))
    aging = table_handler(
        lambda store, args: reports.invoice_aging(store, as_of=as_of_date(args)),
        ["bucket", "invoices", "outstanding_cents"],
    )
    add_as_of(add_leaf(report, "invoice-aging", "outstanding invoice aging", aging))
    nc_aging = table_handler(
        lambda store, args: reports.nonconformance_aging(store, as_of=as_of_date(args)),
        ["code", "job_code", "severity", "opened_on", "age_days", "level"],
    )
    add_as_of(add_leaf(report, "nonconformance-aging", "open nonconformance aging", nc_aging))
    forecast = table_handler(
        lambda store, args: reports.due_forecast(store, as_of=as_of_date(args), months=args.months),
        ["period", "instruments", "customers", "overdue"],
    )
    parser = add_as_of(
        add_leaf(report, "due-forecast", "instruments coming due by month", forecast)
    )
    parser.add_argument("--months", type=int, default=12, help="forecast horizon, 1-36")
    history = table_handler(
        lambda store, args: reports.instrument_history(store, instrument_id=args.instrument),
        [
            "job_code",
            "status",
            "received_on",
            "completed_on",
            "technician_code",
            "standard_code",
            "certificate_number",
            "certificate_result",
            "price_cents",
        ],
    )
    parser = add_leaf(
        report, "instrument-history", "calibration history for an instrument", history
    )
    parser.add_argument("--instrument", type=int, required=True)
    timeline = table_handler(
        lambda store, args: reports.job_timeline(store, job_id=args.job),
        ["created_at", "actor", "action", "entity_type", "detail"],
    )
    parser = add_leaf(report, "job-timeline", "audit timeline for one job", timeline)
    parser.add_argument("--job", type=int, required=True)


def register_registers(
    report: "argparse._SubParsersAction[argparse.ArgumentParser]",
) -> None:
    """Certificate/invoice registers, uncertainty and environment."""
    certificates = table_handler(
        lambda store, args: reports.certificate_register(
            store, start=date_range(args)[0], end=date_range(args)[1], result=args.result
        ),
        [
            "number",
            "issued_on",
            "issued_by",
            "result",
            "job_code",
            "instrument_code",
            "customer_code",
            "technician_code",
            "standard_code",
            "next_due_on",
        ],
    )
    parser = add_leaf(report, "certificates", "certificate register for a date range", certificates)
    add_date_range(parser)
    parser.add_argument("--result", help="pass, fail or indeterminate")
    invoices = table_handler(
        lambda store, args: reports.invoice_register(
            store, as_of=as_of_date(args), status=args.status
        ),
        [
            "number",
            "status",
            "issued_on",
            "customer_code",
            "lines",
            "jobs",
            "total_cents",
            "age_days",
        ],
    )
    parser = add_as_of(add_leaf(report, "invoices", "invoice register", invoices))
    parser.add_argument("--status", help="draft, issued, paid or void")
    promised = table_handler(
        lambda store, args: reports.promised_forecast(
            store, as_of=as_of_date(args), weeks=args.weeks
        ),
        ["period", "jobs", "customers", "technicians", "value_cents"],
    )
    parser = add_as_of(add_leaf(report, "promised-forecast", "promised jobs by week", promised))
    parser.add_argument("--weeks", type=int, default=8, help="forecast horizon, 1-26")
    budgets = table_handler(
        lambda store, args: reports.budget_register(store),
        [
            "procedure_code",
            "instrument_type",
            "components",
            "unit",
            "combined_uncertainty",
            "expanded_uncertainty",
            "dominant_component",
        ],
    )
    add_leaf(report, "uncertainty", "uncertainty budget per procedure", budgets)
    understated = table_handler(
        lambda store, args: reports.understated_points(store),
        [
            "job_code",
            "job_status",
            "label",
            "unit",
            "point_uncertainty",
            "budget_expanded_uncertainty",
            "procedure_code",
        ],
    )
    add_leaf(report, "understated-uncertainty", "points below budget uncertainty", understated)
    environment = table_handler(
        lambda store, args: reports.environment_summary(store),
        [
            "location",
            "readings",
            "temperature_min_c",
            "temperature_max_c",
            "temperature_avg_c",
            "humidity_min_pct",
            "humidity_max_pct",
            "humidity_avg_pct",
            "last_recorded_on",
        ],
    )
    add_leaf(report, "environment", "environmental summary per location", environment)
    history = table_handler(
        lambda store, args: reports.condition_history(
            store, start=date_range(args)[0], end=date_range(args)[1], location=args.location
        ),
        ["id", "location", "temperature_c", "humidity_pct", "recorded_on", "recorded_by"],
    )
    parser = add_leaf(report, "environment-history", "condition readings in a range", history)
    add_date_range(parser)
    parser.add_argument("--location")
