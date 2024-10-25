"""Instrument CLI commands."""

import argparse

from truemark.cli_common import (
    add_group,
    add_id_leaf,
    add_leaf,
    add_pagination,
    fields_outcome,
    page_kwargs,
    table_outcome,
)
from truemark.instruments import (
    create_instrument,
    get_instrument,
    list_instruments,
    retire_instrument,
)
from truemark.store import Store


def _create(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    return fields_outcome(
        create_instrument(
            store,
            actor=args.actor,
            customer_id=args.customer,
            code=args.code,
            description=args.description,
            serial=args.serial,
            interval_months=args.interval_months,
            instrument_type=args.type,
            manufacturer=args.manufacturer,
            model=args.model,
            last_calibrated_on=args.last_calibrated_on,
        )
    )


def _list(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    return table_outcome(
        list_instruments(
            store,
            customer_id=args.customer,
            include_retired=args.include_retired,
            **page_kwargs(args),
        ),
        ["id", "customer_id", "code", "instrument_type", "serial", "next_due_on", "status"],
    )


def _show(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    return fields_outcome(get_instrument(store, args.id))


def _retire(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    return fields_outcome(retire_instrument(store, actor=args.actor, instrument_id=args.id))


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    instruments = add_group(subparsers, "instrument", "customer instruments")
    parser = add_leaf(instruments, "create", "register an instrument", _create, actor=True)
    parser.add_argument("--customer", type=int, required=True)
    parser.add_argument("--code", required=True)
    parser.add_argument("--description", required=True)
    parser.add_argument("--serial", required=True)
    parser.add_argument("--interval-months", type=int, required=True)
    parser.add_argument("--type", help="instrument type, e.g. caliper (for procedures)")
    parser.add_argument("--manufacturer")
    parser.add_argument("--model")
    parser.add_argument("--last-calibrated-on", help="YYYY-MM-DD")
    parser = add_leaf(instruments, "list", "list instruments", _list)
    parser.add_argument("--customer", type=int)
    parser.add_argument("--include-retired", action="store_true")
    add_pagination(parser)
    add_id_leaf(instruments, "show", "show one instrument", _show)
    add_id_leaf(instruments, "retire", "retire an instrument", _retire, actor=True)
