"""Demand forecast and capacity simulation CLI commands."""

import argparse
from typing import Any

from truemark import capacity_sim as sim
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
    _register_capacity(group)


def _scenario_create(store: Store, args: argparse.Namespace) -> Any:
    fields: dict[str, Any] = {"actor": args.actor, "code": args.code, "starts_on": args.starts_on}
    fields.update(horizon_weeks=args.horizon_weeks, demand_multiplier=args.multiplier or "1")
    fields.update(extra_technicians=args.extra_technicians)
    fields["extra_minutes_per_week"] = args.extra_minutes
    fields.update(overtime_pct=args.overtime_pct or "0", demand_source=args.source or "open_jobs")
    fields.update(forecast_id=args.forecast, note=args.note)
    return sim.create_scenario(store, **fields)


def _simulate(store: Store, args: argparse.Namespace) -> Any:
    fields = {"actor": args.actor, "scenario_id": args.id, "run_on": args.on}
    return sim.run_scenario(store, multiplier=args.multiplier, **fields)


def _scenarios(store: Store, args: argparse.Namespace) -> Any:
    return sim.list_scenarios(store, **cc.page_kwargs(args))


def _sensitivity(store: Store, args: argparse.Namespace) -> Any:
    return sim.sensitivity(store, args.id, args.multipliers.split(","))


def _register_capacity(group: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    opts: dict[str, Any] = {"actor": True, "note": True, "flags": ("--code", "--starts-on")}
    opts.update(ids=("--forecast",), optional_flags=("--multiplier", "--overtime-pct", "--source"))
    handler = cc.fields_handler(_scenario_create)
    create = cc.add_leaf(group, "scenario-create", "create a capacity scenario", handler, **opts)
    create.add_argument("--horizon-weeks", type=int, default=12)
    create.add_argument("--extra-technicians", type=int, default=0)
    create.add_argument("--extra-minutes", type=int, default=0, help="per extra technician/week")
    cols = "id code starts_on horizon_weeks demand_multiplier demand_source forecast_id"
    cc.add_table_leaf(
        group, "scenarios", "list capacity scenarios", _scenarios, cc.cols(cols), paged=True
    )
    cols = (
        "id run_on demand_multiplier total_demand_minutes final_backlog_minutes"
        " breach_weeks peak_utilisation_pct required_extra_fte"
    )
    runs = lambda store, args: sim.list_runs(store, args.id)  # noqa: E731
    cc.add_id_table_leaf(group, "runs", "saved runs for a scenario", runs, cc.cols(cols))
    cols = "week_start demand_minutes available_minutes backlog_minutes utilisation_pct breach"
    weeks = lambda store, args: sim.run_weeks(store, args.id)  # noqa: E731
    cc.add_id_table_leaf(group, "run-weeks", "weekly rows for a run", weeks, cc.cols(cols))
    cols = (
        "multiplier total_demand_minutes final_backlog_minutes breach_weeks"
        " peak_utilisation_pct required_extra_fte"
    )
    sens = cc.add_id_table_leaf(
        group, "sensitivity", "backlog sensitivity", _sensitivity, cc.cols(cols)
    )
    sens.add_argument("--multipliers", required=True, help="comma list, e.g. 0.8,1,1.2")
    show = cc.fields_handler(lambda store, args: sim.get_scenario(store, args.id))
    cc.add_id_leaf(group, "scenario", "show one capacity scenario", show)
    cc.add_id_leaf(
        group,
        "simulate",
        "run a capacity scenario",
        cc.fields_handler(_simulate),
        actor=True,
        on=True,
        optional_flags=("--multiplier",),
    )
    compare = cc.fields_handler(lambda store, args: sim.compare_runs(store, args.left, args.right))
    cc.add_leaf(
        group,
        "compare-runs",
        "compare two simulation runs",
        compare,
        required_ids=("--left", "--right"),
    )
