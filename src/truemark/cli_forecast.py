"""Demand forecast CLI commands."""

import argparse

from truemark import cli_common as cc
from truemark.demand_accuracy import accuracy_summary, line_accuracy
from truemark.demand_forecast import generate_forecast, get_forecast
from truemark.demand_report import (
    approve_forecast,
    forecast_lines,
    forecast_summary,
    list_forecasts,
    period_demand,
)
from truemark.store import Store


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    group = cc.add_group(subparsers, "forecast", "demand forecasting by procedure")

    def generate(store: Store, args: argparse.Namespace) -> object:
        return generate_forecast(
            store,
            actor=args.actor,
            code=args.code,
            generated_on=args.on,
            horizon_months=args.horizon_months,
            history_months=args.history_months,
            note=args.note,
        )

    parser = cc.add_leaf(
        group,
        "generate",
        "generate a demand forecast",
        cc.fields_handler(generate),
        actor=True,
        on=True,
        flags=("--code",),
        note=True,
    )
    parser.add_argument("--horizon-months", type=int, default=6)
    parser.add_argument("--history-months", type=int, default=12)
    cc.add_listing_leaf(
        group,
        "list demand forecasts",
        lambda store, args: list_forecasts(store, status=args.status, **cc.page_kwargs(args)),
        cc.cols("id code generated_on generated_by horizon_months history_months status"),
        filter_flags=("--status",),
    )
    cc.add_show_leaf(group, "show one demand forecast", get_forecast)
    lines = cc.add_id_table_leaf(
        group,
        "lines",
        "forecast lines by procedure and period",
        lambda store, args: forecast_lines(store, args.id, procedure_id=args.procedure),
        cc.cols(
            "id procedure_id period expected_jobs low_jobs high_jobs expected_minutes basis_jobs"
        ),
    )
    lines.add_argument("--procedure", type=int)
    cc.add_transition_leaf(
        group,
        "approve",
        "approve a draft forecast",
        lambda store, args: approve_forecast(store, actor=args.actor, forecast_id=args.id),
        on=False,
    )
    cc.add_id_leaf(
        group,
        "summary",
        "forecast totals",
        cc.fields_handler(lambda store, args: forecast_summary(store, args.id)),
    )
    cc.add_id_table_leaf(
        group,
        "periods",
        "expected demand by period",
        lambda store, args: period_demand(store, args.id),
        cc.cols("period expected_jobs low_jobs high_jobs expected_minutes"),
    )
    cc.add_id_leaf(
        group,
        "accuracy",
        "forecast accuracy summary",
        cc.fields_handler(
            lambda store, args: accuracy_summary(store, args.id, as_of=cc.as_of_date(args))
        ),
        as_of=True,
    )
    cc.add_id_table_leaf(
        group,
        "accuracy-lines",
        "scored forecast lines",
        lambda store, args: line_accuracy(store, args.id, as_of=cc.as_of_date(args)),
        cc.cols("procedure_id period expected_jobs low_jobs high_jobs actual_jobs error"),
        as_of=True,
    )
