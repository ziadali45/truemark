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
    create = cc.fields_handler(
        lambda store, args: create_price_list(
            store,
            actor=args.actor,
            code=args.code,
            name=args.name,
            effective_from=args.effective_from,
            effective_to=args.effective_to,
            note=args.note,
        )
    )
    cc.add_leaf(
        group,
        "create",
        "draft a price list",
        create,
        actor=True,
        flags=("--code", "--name", "--effective-from"),
        optional_flags=("--effective-to",),
        note=True,
    )
    listing = cc.table_handler(
        lambda store, args: list_price_lists(store, status=args.status, **cc.page_kwargs(args)),
        cc.cols("id code name effective_from effective_to status created_by"),
    )
    cc.add_leaf(group, "list", "list price lists", listing, status=True, paged=True)
    cc.add_show_leaf(group, "show one price list", get_price_list)
    price = cc.fields_handler(
        lambda store, args: set_price(
            store,
            actor=args.actor,
            price_list_id=args.id,
            procedure_id=args.procedure,
            price_cents=parse_cents("price", args.price),
        )
    )
    parser = cc.add_id_leaf(
        group,
        "set-price",
        "price one procedure in a draft list",
        price,
        actor=True,
        flags=("--price",),
    )
    parser.add_argument("--procedure", type=int, required=True)
    items = cc.table_handler(
        lambda store, args: price_items(store, args.id),
        cc.cols("id price_list_id procedure_id price_cents"),
    )
    cc.add_id_leaf(group, "items", "prices in a list", items)
    activate = cc.fields_handler(
        lambda store, args: activate_price_list(store, actor=args.actor, price_list_id=args.id)
    )
    cc.add_id_leaf(group, "activate", "activate a draft price list", activate, actor=True)
    retire = cc.fields_handler(
        lambda store, args: retire_price_list(store, actor=args.actor, price_list_id=args.id)
    )
    cc.add_id_leaf(group, "retire", "retire a price list", retire, actor=True)
    resolved = cc.fields_handler(
        lambda store, args: resolve_price(
            store, args.procedure, on=parse_date("on", args.on) if args.on else cc.as_of_date(args)
        )
    )
    cc.add_leaf(
        group,
        "resolve",
        "price for a procedure on a date",
        resolved,
        as_of=True,
        on=True,
        required_ids=("--procedure",),
    )
    changes = cc.table_handler(
        lambda store, args: price_changes(store, args.id),
        cc.cols("procedure_id procedure_code price_cents source price_list_code"),
    )
    cc.add_id_leaf(group, "changes", "list prices against procedure prices", changes)
