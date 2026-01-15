"""Operational report commands: revenue, registers and activity.

Split from cli_reports at the report-group seam; cli_reports keeps
the due/summary/audit leaves and the schedule group, this module
registers the ``report`` group leaves. Behaviour is unchanged.
"""

import argparse
from typing import Any

from truemark import analytics, capacity, credit, drift_watchlist, dunning, reports, tax
from truemark import budgets as budget_store
from truemark import uncertainty_sensitivity as sensitivity
from truemark.cli_common import (
    add_date_range,
    add_leaf,
    add_table_leaf,
    as_of_date,
    cols,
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
    columns = [first, *cols("invoices revenue_cents outstanding_cents paid_cents")]
    return table_outcome(items, columns)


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
    add_table_leaf(
        report,
        "standard-usage",
        "work supported by each reference standard",
        lambda store, args: reports.standard_usage(store),
        cols("code active expires_on jobs open_jobs completed_jobs certificates last_used_on"),
    )
    add_table_leaf(
        report,
        "technicians",
        "technician performance",
        lambda store, args: reports.technician_performance(store),
        cols(
            "code completed_jobs average_turnaround_days certificates_pass "
            "certificates_fail certificates_indeterminate pass_rate_percent"
        ),
    )
    add_table_leaf(
        report,
        "customers",
        "customer activity",
        lambda store, args: reports.customer_activity(store, as_of=as_of_date(args)),
        cols(
            "code active instruments overdue_instruments open_jobs "
            "completed_jobs certificates outstanding_cents"
        ),
        as_of=True,
    )
    add_table_leaf(
        report,
        "invoice-aging",
        "outstanding invoice aging",
        lambda store, args: reports.invoice_aging(store, as_of=as_of_date(args)),
        cols("bucket invoices outstanding_cents"),
        as_of=True,
    )
    add_table_leaf(
        report,
        "nonconformance-aging",
        "open nonconformance aging",
        lambda store, args: reports.nonconformance_aging(store, as_of=as_of_date(args)),
        cols("code job_code severity opened_on age_days level"),
        as_of=True,
    )
    parser = add_table_leaf(
        report,
        "due-forecast",
        "instruments coming due by month",
        lambda store, args: reports.due_forecast(
            store, as_of=as_of_date(args), months=12 if args.months is None else args.months
        ),
        cols("period instruments customers overdue"),
        as_of=True,
    )
    parser.add_argument("--months", type=int, help="forecast horizon 1-36, default 12")
    add_table_leaf(
        report,
        "instrument-history",
        "calibration history for an instrument",
        lambda store, args: reports.instrument_history(store, instrument_id=args.instrument),
        cols(
            "job_code status received_on completed_on technician_code standard_code "
            "certificate_number certificate_result price_cents"
        ),
        required_ids=("--instrument",),
    )
    add_table_leaf(
        report,
        "job-timeline",
        "audit timeline for one job",
        lambda store, args: reports.job_timeline(store, job_id=args.job),
        cols("created_at actor action entity_type detail"),
        required_ids=("--job",),
    )


def register_registers(
    report: "argparse._SubParsersAction[argparse.ArgumentParser]",
) -> None:
    """Certificate/invoice registers, uncertainty and environment."""
    certificates = table_handler(
        lambda store, args: reports.certificate_register(
            store, start=date_range(args)[0], end=date_range(args)[1], result=args.result
        ),
        cols(
            "number issued_on issued_by result job_code instrument_code "
            "customer_code technician_code standard_code next_due_on"
        ),
    )
    parser = add_leaf(
        report,
        "certificates",
        "certificate register for a date range",
        certificates,
        optional_flags=("--result",),
    )
    add_date_range(parser)
    invoices = table_handler(
        lambda store, args: reports.invoice_register(
            store, as_of=as_of_date(args), status=args.status
        ),
        cols("number status issued_on customer_code lines jobs total_cents age_days"),
    )
    add_leaf(report, "invoices", "invoice register", invoices, as_of=True, status=True)
    promised = table_handler(
        lambda store, args: reports.promised_forecast(
            store, as_of=as_of_date(args), weeks=8 if args.weeks is None else args.weeks
        ),
        cols("period jobs customers technicians value_cents"),
    )
    parser = add_leaf(report, "promised-forecast", "promised jobs by week", promised, as_of=True)
    parser.add_argument("--weeks", type=int, help="forecast horizon 1-26, default 8")
    budgets = table_handler(
        lambda store, args: reports.budget_register(store),
        cols(
            "procedure_code instrument_type components unit combined_uncertainty "
            "expanded_uncertainty dominant_component budget_error"
        ),
    )
    add_leaf(report, "uncertainty", "uncertainty budget per procedure", budgets)
    ranking = table_handler(
        lambda store, args: list(
            sensitivity.sensitivity_report(
                budget_store.procedure_budget(store, args.procedure).result
            ).rows
        ),
        cols(
            "rank name kind contribution variance_share_pct cumulative_share_pct expanded_if_halved"
        ),
    )
    add_leaf(
        report,
        "budget-sensitivity",
        "budget components ranked by variance share",
        ranking,
        required_ids=("--procedure",),
    )
    understated = table_handler(
        lambda store, args: reports.understated_points(store),
        cols(
            "job_code job_status label unit point_uncertainty "
            "budget_expanded_uncertainty procedure_code"
        ),
    )
    add_leaf(report, "understated-uncertainty", "points below budget uncertainty", understated)
    unassessable = table_handler(
        lambda store, args: reports.unassessable_points(store),
        cols("job_code label procedure_code reason"),
    )
    add_leaf(report, "unassessable-uncertainty", "points with no computable budget", unassessable)
    environment = table_handler(
        lambda store, args: reports.environment_summary(store),
        cols(
            "location readings temperature_min_c temperature_max_c temperature_avg_c "
            "humidity_min_pct humidity_max_pct humidity_avg_pct last_recorded_on"
        ),
    )
    add_leaf(report, "environment", "environmental summary per location", environment)
    history = table_handler(
        lambda store, args: reports.condition_history(
            store, start=date_range(args)[0], end=date_range(args)[1], location=args.location
        ),
        cols("id location temperature_c humidity_pct recorded_on recorded_by"),
    )
    parser = add_leaf(
        report,
        "environment-history",
        "condition readings in a range",
        history,
        optional_flags=("--location",),
    )
    add_date_range(parser)


def register_analytics(
    report: "argparse._SubParsersAction[argparse.ArgumentParser]",
) -> None:
    """Statements, drift, credit, capacity, tax and activity reports."""
    statement = table_handler(
        lambda store, args: reports.customer_statement(
            store, customer_id=args.customer, start=date_range(args)[0], end=date_range(args)[1]
        ),
        cols("entry_on kind reference debit_cents credit_cents balance_cents"),
    )
    parser = add_leaf(
        report,
        "statement",
        "customer statement of account",
        statement,
        required_ids=("--customer",),
    )
    add_date_range(parser)
    overdue = table_handler(
        lambda store, args: reports.overdue_invoices(
            store,
            as_of=as_of_date(args),
            min_age_days=31 if args.min_age_days is None else args.min_age_days,
        ),
        cols("number customer_code issued_on age_days balance_cents level"),
    )
    parser = add_leaf(report, "overdue-invoices", "dunning list", overdue, as_of=True)
    parser.add_argument("--min-age-days", type=int, help="minimum age days, default 31")
    drift_columns = cols(
        "instrument_code label readings last_deviation "
        "drift_per_month months_to_breach out_of_control"
    )
    drift = table_handler(
        lambda store, args: drift_watchlist.instrument_drift(store, args.instrument),
        drift_columns,
    )
    add_leaf(
        report, "drift", "drift summary for one instrument", drift, required_ids=("--instrument",)
    )
    watchlist = table_handler(
        lambda store, args: drift_watchlist.drift_watchlist(
            store, min_readings=2 if args.min_readings is None else args.min_readings
        ),
        drift_columns,
    )
    parser = add_leaf(report, "drift-watchlist", "soonest predicted tolerance breach", watchlist)
    parser.add_argument("--min-readings", type=int, help="minimum readings, default 2")
    exposure = table_handler(
        lambda store, args: credit.credit_exposure_report(store),
        cols("customer_code credit_limit_cents exposure_cents headroom_cents utilisation_pct"),
    )
    add_leaf(report, "credit-exposure", "customer credit exposure", exposure)
    load = table_handler(
        lambda store, args: capacity.capacity_report(store, week_of=args.week_of),
        cols(
            "technician_code capacity_minutes booked_minutes headroom_minutes "
            "open_jobs utilisation_pct"
        ),
    )
    add_leaf(report, "capacity", "technician capacity for a week", load, flags=("--week-of",))
    tax_rows = table_handler(
        lambda store, args: tax.tax_report(store, start=args.start, end=args.end),
        cols("period invoices subtotal_cents tax_cents total_cents"),
    )
    parser = add_leaf(report, "tax", "sales tax by month", tax_rows)
    add_date_range(parser)
    due = table_handler(
        lambda store, args: dunning.due_reminders(store, as_of=args.as_of),
        cols(
            "invoice_id number customer_code due_on days_overdue balance_cents "
            "next_level last_level_sent"
        ),
    )
    add_leaf(report, "due-reminders", "reminders now due", due, flags=("--as-of",))
    activity = table_handler(
        lambda store, args: analytics.actor_activity(store, start=args.start, end=args.end),
        cols(
            "actor actions entity_types first_action_on last_action_on top_action top_action_count"
        ),
    )
    parser = add_leaf(report, "actor-activity", "audit activity per actor", activity)
    add_date_range(parser)
    conversion = table_handler(
        lambda store, args: analytics.quote_conversion(store, start=args.start, end=args.end),
        cols(
            "period quoted accepted declined expired open_quotes conversion_pct "
            "quoted_cents accepted_cents"
        ),
    )
    parser = add_leaf(report, "quote-conversion", "quotation outcomes by month", conversion)
    add_date_range(parser)
