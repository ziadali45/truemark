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

from truemark import capacity_whatif as whatif
from truemark import capacity_whatif_plans as plans
from truemark import cli_common as cc

_CREATE = (
    "actor code scenario_id:scenario name extra_minutes_per_week:extra#~0"
    " available_pct~0 demand_multiplier:multiplier created_on:on note?"
)


class DemandCut(NamedTuple):
    scenario_id: int
    required_demand_cut_pct: Decimal | None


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
            lambda store, args: whatif.lever_table(store, args.id),
            "lever total_demand_minutes final_backlog_minutes breach_weeks backlog_delta_minutes",
            id_scoped=True,
        ),
        cc.table(
            "plans",
            "saved what-if plans",
            lambda store, args: plans.list_plans(
                store, scenario_id=args.scenario, status=args.status, **cc.page_kwargs(args)
            ),
            "id code scenario_id name extra_minutes_per_week available_pct status",
            status=True,
            paged=True,
            ids=("--scenario",),
        ),
        cc.table(
            "plan-compare",
            "plans for a scenario, best clearance first",
            lambda store, args: plans.compare_plans(store, args.id),
            "plan_code total_demand_minutes final_backlog_minutes breach_weeks clears",
            id_scoped=True,
        ),
    )
    _register_plans(group)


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
