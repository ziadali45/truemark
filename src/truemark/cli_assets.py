"""Equipment asset CLI commands.

Assets are the laboratory's own measurement equipment: acquired,
maintained, retired and disposed of, with every status change in
the lifecycle event log. Intermediate-check plans may target an
asset (see the ``check`` group); a quarantined asset cannot return
to service until a second person's recheck releases it.
"""

import argparse

from truemark import cli_common as cc
from truemark.assets import acquire_asset, get_asset
from truemark.assets_lifecycle import dispose_asset, list_assets, transition_asset
from truemark.assets_register import asset_register, list_asset_events
from truemark.money import parse_cents


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    group = cc.add_group(subparsers, "asset", "measurement equipment assets")
    acquire = cc.fields_handler(
        lambda store, args: acquire_asset(
            store,
            actor=args.actor,
            code=args.code,
            name=args.name,
            category=args.category,
            acquired_on=args.on,
            cost_cents=parse_cents("cost", args.cost),
            useful_life_months=args.life_months,
            serial=args.serial,
            supplier=args.supplier,
            salvage_cents=parse_cents("salvage", args.salvage) if args.salvage else 0,
        )
    )
    parser = cc.add_leaf(
        group,
        "acquire",
        "acquire an equipment asset",
        acquire,
        actor=True,
        on=True,
        flags=("--code", "--name", "--category", "--cost"),
        optional_flags=("--serial", "--supplier", "--salvage"),
    )
    parser.add_argument("--life-months", type=int, required=True)
    listing = cc.table_handler(
        lambda store, args: list_assets(
            store, status=args.status, category=args.category, **cc.page_kwargs(args)
        ),
        cc.cols("id code name category status acquired_on cost_cents"),
    )
    listing_parser = cc.add_list_leaf(group, "list equipment assets", listing, status=True)
    listing_parser.add_argument("--category", help="only assets in this category")
    cc.add_show_leaf(group, "show one asset", get_asset)
    transition_parser = cc.add_transition_leaf(
        group,
        "transition",
        "maintenance, return to service, or retire",
        lambda store, args: transition_asset(
            store,
            actor=args.actor,
            asset_id=args.id,
            target=args.target,
            on=args.on,
            note=args.note,
            cost_cents=parse_cents("cost", args.cost) if args.cost else 0,
        ),
        note=True,
    )
    transition_parser.add_argument("--target", required=True, help="maintenance/in_service/retired")
    transition_parser.add_argument("--cost", help="maintenance cost, e.g. 500.00")
    dispose_parser = cc.add_transition_leaf(
        group,
        "dispose",
        "dispose of an asset",
        lambda store, args: dispose_asset(
            store,
            actor=args.actor,
            asset_id=args.id,
            method=args.method,
            disposed_on=args.on,
            proceeds_cents=parse_cents("proceeds", args.proceeds) if args.proceeds else 0,
            note=args.note,
        ),
        note=True,
    )
    dispose_parser.add_argument("--method", required=True, help="sold/scrapped/donated/returned")
    dispose_parser.add_argument("--proceeds", help="disposal proceeds, e.g. 250.00")
    cc.add_id_table_leaf(
        group,
        "events",
        "asset lifecycle events",
        lambda store, args: list_asset_events(store, args.id),
        cc.cols("id kind occurred_on recorded_by cost_cents note"),
    )
    register_leaf = cc.fields_handler(
        lambda store, args: asset_register(store, as_of=cc.as_of_date(args))
    )
    cc.add_leaf(group, "register", "asset register totals", register_leaf, as_of=True)
