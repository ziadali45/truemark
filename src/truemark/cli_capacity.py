"""Capacity what-if CLI: inverse questions and saved plans.

`capacity breakeven`, `capacity required-minutes` and
`capacity demand-cut` answer how much room a scenario has;
`capacity levers` prices single-lever alternatives. Saved
plans (`capacity plan-create` onwards) pin a lever bundle
so the decision and its numbers stay on record together.
"""

import argparse
from decimal import Decimal
from typing import NamedTuple

from truemark import capacity_compare as compare
from truemark import capacity_ramp as ramp
from truemark import capacity_whatif as whatif
from truemark import capacity_whatif_plans as plans
from truemark import cli_common as cc
from truemark.store import Store

_CREATE = (
    "actor code scenario_id:scenario name extra_minutes_per_week:extra#~0"
    " available_pct~0 demand_multiplier:multiplier created_on:on note?"
)


class DemandCut(NamedTuple):
    scenario_id: int
    required_demand_cut_pct: Decimal | None


class LatestStart(NamedTuple):
    scenario_id: int
    latest_start_week: int | None
    clears: bool


_RAMP = "scenario_id:id start_week:start#~1 ramp_weeks:ramp#~4 full_extra_minutes:extra#"


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    group = cc.add_group(subparsers, "capacity", "capacity what-if analysis and plans")
    cc.leaves(
        group,
        cc.show_leaf(
            "breakeven",
            "highest demand multiplier with no breach week",
            cc.producer(whatif.breakeven_multiplier, "scenario_id:id"),
        ),
        cc.show_leaf(
            "required-minutes",
            "extra minutes a week that clear every breach",
            cc.producer(whatif.required_extra_minutes, "scenario_id:id"),
        ),
        cc.show_leaf(
            "demand-cut",
            "demand reduction percent that clears breaches",
            lambda store, args: DemandCut(args.id, whatif.required_demand_cut_pct(store, args.id)),
        ),
    )
    cc.tables(
        group,
        cc.table(
            "levers",
            "single-lever alternatives against the base scenario",
            cc.producer(whatif.lever_table, "scenario_id:id"),
            "lever total_demand_minutes final_backlog_minutes breach_weeks backlog_delta_minutes",
            id_scoped=True,
        ),
        cc.table(
            "plans",
            "saved what-if plans",
            cc.producer(plans.list_plans, "scenario_id:scenario status limit offset"),
            "id code scenario_id name extra_minutes_per_week available_pct status",
            status=True,
            paged=True,
            ids=("--scenario",),
        ),
        cc.table(
            "plan-compare",
            "plans for a scenario, best clearance first",
            cc.producer(plans.compare_plans, "scenario_id:id"),
            "plan_code total_demand_minutes final_backlog_minutes breach_weeks clears",
            id_scoped=True,
        ),
    )
    _register_plans(group)
    _register_ramp(group)
    _register_compare(group)


def _latest(store: Store, args: argparse.Namespace) -> LatestStart:
    outcome = ramp.latest_start(
        store,
        args.id,
        ramp_weeks=int(args.ramp or 4),
        full_extra_minutes=int(args.extra),
    )
    week = outcome.start_week if outcome else None
    return LatestStart(args.id, week, outcome is not None)


def _register_ramp(group: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    cc.leaves(
        group,
        cc.show_leaf(
            "ramp",
            "whether a staffing ramp clears every breach",
            cc.producer(ramp.ramp_outcome, _RAMP),
            flags=("--extra",),
            optional_flags=("--start", "--ramp"),
        ),
        cc.show_leaf(
            "latest-start",
            "last ramp start week that still clears",
            _latest,
            flags=("--extra",),
            optional_flags=("--ramp",),
        ),
    )
    cc.tables(
        group,
        cc.table(
            "ramp-weeks",
            "week-by-week staffing ramp detail",
            cc.producer(ramp.ramp_weeks_detail, _RAMP),
            "week extra_minutes available_minutes backlog_minutes breach",
            id_scoped=True,
            flags=("--extra",),
            optional_flags=("--start", "--ramp"),
        ),
    )


def _register_plans(group: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    decide = "actor plan_id:id on note"
    cc.leaves(
        group,
        cc.leaf(
            "plan-create",
            "save a lever bundle as a draft what-if plan",
            cc.producer(plans.create_plan, _CREATE),
            actor=True,
            required_ids=("--scenario",),
            flags=("--code", "--name"),
            optional_flags=("--extra", "--available-pct", "--multiplier", "--on", "--note"),
        ),
        cc.show_leaf(
            "plan-show", "show one what-if plan", cc.producer(plans.get_plan, "plan_id:id")
        ),
        cc.show_leaf(
            "plan-evaluate",
            "re-simulate a scenario under a plan's levers",
            cc.producer(plans.evaluate_plan, "plan_id:id"),
        ),
        cc.actor_leaf(
            "plan-adopt",
            "adopt a draft what-if plan",
            cc.producer(plans.adopt_plan, decide),
            flags=("--note",),
            optional_flags=("--on",),
        ),
        cc.actor_leaf(
            "plan-discard",
            "discard a draft what-if plan",
            cc.producer(plans.discard_plan, decide),
            flags=("--note",),
            optional_flags=("--on",),
        ),
    )


def _register_compare(group: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    pair = {"required_ids": ("--left", "--right")}
    cc.leaves(
        group,
        cc.leaf(
            "scenario-compare",
            "two scenarios side by side, winner named",
            cc.producer(compare.compare_scenarios, "left_id:left right_id:right"),
            **pair,
        ),
        cc.leaf(
            "portfolio",
            "headline over every saved scenario",
            cc.producer(compare.portfolio_summary, ""),
        ),
    )
    cc.tables(
        group,
        cc.table(
            "scenario-ranking",
            "every scenario simulated, best coping first",
            cc.producer(compare.scenario_ranking, ""),
            "code clears breach_weeks final_backlog_minutes peak_utilisation_pct",
        ),
        cc.table(
            "scenario-weeks",
            "backlog paths aligned by week",
            cc.producer(compare.week_by_week, "left_id:left right_id:right"),
            "week_start left_backlog_minutes right_backlog_minutes backlog_delta_minutes",
            **pair,
        ),
        cc.table(
            "plan-effectiveness",
            "saved plans priced per extra minute",
            cc.producer(compare.plan_effectiveness, "scenario_id:id"),
            "plan_code status extra_minutes_per_week backlog_cleared_minutes clears verdict",
            id_scoped=True,
        ),
    )
    cc.add_leaf(
        group,
        "winner-flip",
        "demand level where the comparison winner flips",
        cc.fields_handler(cc.producer(compare.winner_flip_point, "left_id:left right_id:right")),
        required_ids=("--left", "--right"),
    )
    cc.add_table_leaf(
        group,
        "plan-portfolio",
        "saved-plan position per scenario",
        cc.producer(compare.plan_portfolio, ""),
        cc.cols("scenario_code plans adopted cheapest_clearing_plan verdict"),
    )
    cc.add_table_leaf(
        group,
        "headroom",
        "demand growth each scenario absorbs",
        cc.producer(compare.headroom_ranking, ""),
        cc.cols("scenario_code demand_multiplier breach_weeks headroom_pct verdict"),
    )
    cc.add_table_leaf(
        group,
        "peak-weeks",
        "worst week and recovery per scenario",
        cc.producer(compare.peak_weeks, ""),
        cc.cols("scenario_code peak_week_start peak_backlog_minutes breach_weeks verdict"),
    )
    cc.add_table_leaf(
        group,
        "slack",
        "unused bought capacity per scenario",
        cc.producer(compare.slack_profile, ""),
        cc.cols("scenario_code slack_minutes slack_weeks idle_pct verdict"),
    )
    cc.add_table_leaf(
        group,
        "lever-dependence",
        "which lever each scenario depends on",
        cc.producer(compare.lever_dependence, ""),
        cc.cols("scenario_code breach_weeks breaches_without_extra verdict"),
    )
    cc.add_table_leaf(
        group,
        "backlog-ageing",
        "how long backlog lives per scenario",
        cc.producer(compare.backlog_ageing, ""),
        cc.cols("scenario_code backlog_week_minutes weeks_backlogged verdict"),
    )
    cc.add_table_leaf(
        group,
        "utilisation-stability",
        "whether each scenario runs steady or lurches",
        cc.producer(compare.utilisation_stability, ""),
        cc.cols("scenario_code median_utilisation_pct spread_pct weeks_over_ninety verdict"),
    )
