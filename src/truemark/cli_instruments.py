"""Instrument CLI commands."""

import argparse

from truemark.cli_common import add_group, add_leaf
from truemark.instruments import (
    create_instrument,
    get_instrument,
    list_instruments,
    retire_instrument,
)
from truemark.render import render_fields, render_table
from truemark.store import Store


def _create(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    instrument = create_instrument(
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
    return instrument, render_fields(instrument)


def _list(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    instruments = list_instruments(
        store, customer_id=args.customer, include_retired=args.include_retired
    )
    return instruments, render_table(
        instruments,
        ["id", "customer_id", "code", "description", "serial", "next_due_on", "status"],
    )


def _show(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    instrument = get_instrument(store, args.id)
    return instrument, render_fields(instrument)


def _retire(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    instrument = retire_instrument(store, actor=args.actor, instrument_id=args.id)
    return instrument, render_fields(instrument)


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
    parser = add_leaf(instruments, "show", "show one instrument", _show)
    parser.add_argument("id", type=int)
    parser = add_leaf(instruments, "retire", "retire an instrument", _retire, actor=True)
    parser.add_argument("id", type=int)
