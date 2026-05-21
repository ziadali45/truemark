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
from truemark import cli_common as cc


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
    )
