"""Equipment asset CLI commands.

Assets are the laboratory's own measurement equipment: acquired,
maintained, retired and disposed of, with every status change in
the lifecycle event log. Intermediate-check plans may target an
asset (see the ``check`` group); a quarantined asset cannot return
to service until a second person's recheck releases it.
"""

import argparse

from truemark import cli_common as cc
from truemark import equipment_replacement as replacement
from truemark.assets import acquire_asset, get_asset
from truemark.assets_depreciation import asset_schedule, get_policy, set_policy
from truemark.assets_depreciation_report import (
    annual_charge_summary,
    book_value_report,
    get_write_off,
)
from truemark.assets_lifecycle import dispose_asset, list_assets, transition_asset
from truemark.assets_register import asset_register, list_asset_events
from truemark.errors import BlockedError
from truemark.store import Store


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    group = cc.add_group(subparsers, "asset", "measurement equipment assets")
    parsers = cc.register_leaves(
        group,
        [
            cc.leaf(
                "acquire",
                "acquire an equipment asset",
                cc.producer(
                    acquire_asset,
                    "actor code name category acquired_on:on cost_cents:cost$"
                    " useful_life_months:life_months serial supplier"
                    " salvage_cents:salvage$~0",
                ),
                actor=True,
                on=True,
                flags=("--code", "--name", "--category", "--cost"),
                optional_flags=("--serial", "--supplier", "--salvage"),
            ),
            cc.leaf(
                "register",
                "asset register totals",
                lambda store, args: asset_register(store, as_of=cc.as_of_date(args)),
                as_of=True,
            ),
        ],
    )
    parsers["acquire"].add_argument("--life-months", type=int, required=True)
    listing = cc.register_tables(
        group,
        [
            cc.table(
                "list",
                "list equipment assets",
                lambda store, args: list_assets(
                    store, status=args.status, category=args.category, **cc.page_kwargs(args)
                ),
                "id code name category status acquired_on cost_cents",
                status=True,
                paged=True,
            )
        ],
    )
    listing["list"].add_argument("--category", help="only assets in this category")
    cc.add_show_leaf(group, "show one asset", get_asset)
    transitions = {
        "transition": cc.add_transition_leaf(
            group,
            "transition",
            "maintenance, return to service, or retire",
            cc.producer(transition_asset, "actor asset_id:id target on note cost_cents:cost$~0"),
            note=True,
        ),
        "dispose": cc.add_transition_leaf(
            group,
            "dispose",
            "dispose of an asset",
            cc.producer(
                dispose_asset,
                "actor asset_id:id method disposed_on:on proceeds_cents:proceeds$~0 note",
            ),
            note=True,
        ),
    }
    transitions["transition"].add_argument(
        "--target", required=True, help="maintenance/in_service/retired"
    )
    transitions["transition"].add_argument("--cost", help="maintenance cost, e.g. 500.00")
    transitions["dispose"].add_argument(
        "--method", required=True, help="sold/scrapped/donated/returned"
    )
    transitions["dispose"].add_argument("--proceeds", help="disposal proceeds, e.g. 250.00")
    cc.register_tables(
        group,
        [
            cc.table(
                "events",
                "asset lifecycle events",
                lambda store, args: list_asset_events(store, args.id),
                "id kind occurred_on recorded_by cost_cents note",
            )
        ],
        id_scoped=True,
    )
    _register_depreciation(group)
    _register_replacement(group)


def _required(store: Store, asset_id: int, kind: str) -> object:
    found = get_policy(store, asset_id) if kind == "policy" else get_write_off(store, asset_id)
    if found is None:
        raise BlockedError(f"asset {asset_id} has no depreciation {kind} recorded")
    return found


def _register_depreciation(group: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    parsers = cc.register_leaves(
        group,
        [
            cc.leaf(
                "depreciation-set",
                "set depreciation method for an asset",
                cc.producer(
                    set_policy,
                    "actor asset_id:id method annual_rate_bps:rate_bps#~0 set_on:on",
                ),
                actor=True,
                on=True,
                flags=("--method",),
            ),
            cc.leaf(
                "depreciation-policy",
                "show depreciation policy for an asset",
                lambda store, args: _required(store, args.id, "policy"),
            ),
            cc.leaf(
                "write-off",
                "show disposal write-off for an asset",
                lambda store, args: _required(store, args.id, "write-off"),
            ),
        ],
        id_scoped=True,
    )
    parsers["depreciation-set"].add_argument(
        "--rate-bps", type=int, help="annual declining-balance rate, basis points"
    )
    cc.register_tables(
        group,
        [
            cc.table(
                "depreciation-schedule",
                "monthly depreciation schedule",
                lambda store, args: asset_schedule(store, args.id),
                "period period_end opening_cents charge_cents accumulated_cents closing_cents",
            ),
        ],
        id_scoped=True,
    )
    book_values = cc.register_tables(
        group,
        [
            cc.table(
                "book-values",
                "book values under depreciation policies",
                lambda store, args: book_value_report(
                    store, as_of=cc.as_of_date(args), include_disposed=args.include_disposed
                ),
                "asset_code category status method cost_cents accumulated_cents"
                " book_value_cents salvage_cents",
                as_of=True,
            )
        ],
    )
    book_values["book-values"].add_argument("--include-disposed", action="store_true")
    annual = cc.register_tables(
        group,
        [
            cc.table(
                "depreciation-annual",
                "depreciation charged in a calendar year",
                lambda store, args: annual_charge_summary(store, year=args.year),
                "asset_code method year charge_cents accumulated_cents closing_cents",
            )
        ],
    )
    annual["depreciation-annual"].add_argument("--year", type=int, required=True)


def _register_replacement(group: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    """Replacement score, schedule, budget and plan leaves."""
    tables = cc.register_tables(
        group,
        [
            cc.table(
                "replacement-scores",
                "replacement score per asset, worst first",
                lambda store, args: replacement.replacement_scores(
                    store, as_of=cc.as_of_text(args)
                ),
                "asset_code category status age_months age_ratio_pct"
                " maintenance_events_12m maintenance_cost_12m_cents"
                " book_value_cents score tier",
                as_of=True,
            ),
            cc.table(
                "replacement-schedule",
                "assets due for replacement inside the horizon",
                lambda store, args: replacement.replacement_schedule(
                    store, as_of=cc.as_of_text(args), horizon_months=args.horizon_months
                ),
                "asset_code category tier score replace_on estimated_cost_cents book_value_cents",
                as_of=True,
            ),
            cc.table(
                "replacement-budget",
                "replacement spend by year with running total",
                lambda store, args: replacement.budget_rollup(
                    store, as_of=cc.as_of_text(args), horizon_months=args.horizon_months
                ),
                "year assets_due estimated_cents cumulative_cents",
                as_of=True,
            ),
            cc.table(
                "replacement-budget-categories",
                "replacement spend grouped by category",
                lambda store, args: replacement.budget_by_category(
                    store, as_of=cc.as_of_text(args), horizon_months=args.horizon_months
                ),
                "category assets_due estimated_cents",
                as_of=True,
            ),
            cc.table(
                "replacement-plans",
                "equipment replacement plans",
                lambda store, args: replacement.list_plans(
                    store, status=args.status, **cc.page_kwargs(args)
                ),
                "id code asset_id planned_on budget_cents score_at_plan status",
                status=True,
                paged=True,
            ),
        ],
    )
    for verb in ("replacement-schedule", "replacement-budget", "replacement-budget-categories"):
        tables[verb].add_argument("--horizon-months", type=int, default=36)
    cc.register_leaves(
        group,
        [
            cc.leaf(
                "replacement-plan",
                "plan one asset's replacement, freezing its score",
                cc.producer(
                    replacement.create_plan,
                    "actor code asset_id:asset planned_on budget_cents:budget$ created_on:on note",
                ),
                actor=True,
                on=True,
                note=True,
                flags=("--code", "--planned-on", "--budget"),
                required_ids=("--asset",),
            ),
            cc.leaf(
                "replacement-plan-transition",
                "approve, defer, complete or cancel a plan",
                cc.producer(replacement.transition_plan, "actor plan_id:id target on note"),
                actor=True,
                on=True,
                note=True,
                id_scoped=True,
                flags=("--target",),
            ),
        ],
    )
