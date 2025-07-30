"""Price list CLI commands."""

import argparse

from truemark import cli_common as cc
from truemark.dates import parse_date
from truemark.money import parse_cents
from truemark.price_activation import (
    activate_price_list,
    price_changes,
    resolve_price,
    retire_price_list,
)
from truemark.price_lists import (
    create_price_list,
    get_price_list,
    list_price_lists,
    price_items,
    set_price,
)


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    group = cc.add_group(subparsers, "price-list", "versioned price lists")
    create = cc.add_create_leaf(
        group,
        "draft a price list",
        lambda store, args: create_price_list(
            store,
            actor=args.actor,
            code=args.code,
            name=args.name,
            effective_from=args.effective_from,
            effective_to=args.effective_to,
            note=args.note,
        ),
        ("--code", "--name", "--effective-from"),
    )
    cc.add_flags(create, optional=("--effective-to", "--note"))
    cc.add_listing_leaf(
        group,
        "list price lists",
        lambda store, args: list_price_lists(store, status=args.status, **cc.page_kwargs(args)),
        cc.cols("id code name effective_from effective_to status created_by"),
        filter_flags=("--status",),
    )
    cc.add_show_leaf(group, "show one price list", get_price_list)
    price = cc.add_id_leaf(
        group,
        "set-price",
        "price one procedure in a draft list",
        cc.fields_handler(
            lambda store, args: set_price(
                store,
                actor=args.actor,
                price_list_id=args.id,
                procedure_id=args.procedure,
                price_cents=parse_cents("price", args.price),
            )
        ),
        actor=True,
        flags=("--price",),
    )
    price.add_argument("--procedure", type=int, required=True)
    cc.add_id_table_leaf(
        group,
        "items",
        "prices in a list",
        lambda store, args: price_items(store, args.id),
        cc.cols("id price_list_id procedure_id price_cents"),
    )
    cc.add_transition_leaf(
        group,
        "activate",
        "activate a draft price list",
        lambda store, args: activate_price_list(store, actor=args.actor, price_list_id=args.id),
        on=False,
    )
    cc.add_transition_leaf(
        group,
        "retire",
        "retire a price list",
        lambda store, args: retire_price_list(store, actor=args.actor, price_list_id=args.id),
        on=False,
    )
    # --on is optional: without it the price resolves as of today.
    cc.add_leaf(
        group,
        "resolve",
        "price for a procedure on a date",
        cc.fields_handler(
            lambda store, args: resolve_price(
                store,
                args.procedure,
                on=parse_date("on", args.on) if args.on else cc.as_of_date(args),
            )
        ),
        as_of=True,
        required_ids=("--procedure",),
        optional_flags=("--on",),
    )
    cc.add_id_table_leaf(
        group,
        "changes",
        "list prices against procedure prices",
        lambda store, args: price_changes(store, args.id),
        cc.cols("procedure_id procedure_code price_cents source price_list_code"),
    )
