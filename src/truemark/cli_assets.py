"""Equipment asset CLI commands."""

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
    parser = cc.add_leaf(group, "acquire", "acquire an equipment asset", acquire, actor=True)
    cc.add_flags(
        parser,
        ("--code", "--name", "--category", "--cost"),
        ("--serial", "--supplier", "--salvage"),
    )
    parser.add_argument("--life-months", type=int, required=True)
    cc.add_on(parser)
    listing = cc.table_handler(
        lambda store, args: list_assets(
            store, status=args.status, category=args.category, **cc.page_kwargs(args)
        ),
        cc.cols("id code name category status acquired_on cost_cents"),
    )
    parser = cc.add_list_leaf(group, "list equipment assets", listing)
    cc.add_status_filter(parser)
    parser.add_argument("--category")
    cc.add_show_leaf(group, "show one asset", get_asset)
    parser = cc.add_transition_leaf(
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
    )
    parser.add_argument("--target", required=True, help="maintenance, in_service or retired")
    cc.add_note(parser)
    parser.add_argument("--cost", help="maintenance cost, e.g. 500.00")
    parser = cc.add_transition_leaf(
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
    )
    parser.add_argument("--method", required=True, help="sold, scrapped, donated or returned")
    parser.add_argument("--proceeds")
    cc.add_note(parser)
    events = cc.table_handler(
        lambda store, args: list_asset_events(store, args.id),
        cc.cols("id kind occurred_on recorded_by cost_cents note"),
    )
    cc.add_id_leaf(group, "events", "asset lifecycle events", events)
    register_leaf = cc.fields_handler(
        lambda store, args: asset_register(store, as_of=cc.as_of_date(args))
    )
    parser = cc.add_leaf(group, "register", "asset register totals", register_leaf)
    cc.add_as_of(parser)
