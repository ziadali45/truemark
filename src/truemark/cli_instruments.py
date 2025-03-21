"""Instrument CLI commands."""

import argparse

from truemark import cli_common as cc
from truemark import cli_custody, history, intervals
from truemark.instruments import (
    create_instrument,
    get_instrument,
    list_instruments,
    retire_instrument,
)
from truemark.store import Store


def _create(store: Store, args: argparse.Namespace) -> object:
    return create_instrument(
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


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    instruments = cc.add_group(subparsers, "instrument", "customer instruments")
    parser = cc.add_leaf(
        instruments, "create", "register an instrument", cc.fields_handler(_create), actor=True
    )
    parser.add_argument("--customer", type=int, required=True)
    parser.add_argument("--code", required=True)
    parser.add_argument("--description", required=True)
    parser.add_argument("--serial", required=True)
    parser.add_argument("--interval-months", type=int, required=True)
    parser.add_argument("--type", help="instrument type, e.g. caliper (for procedures)")
    parser.add_argument("--manufacturer")
    parser.add_argument("--model")
    parser.add_argument("--last-calibrated-on", help="YYYY-MM-DD")
    listing = cc.table_handler(
        lambda store, args: list_instruments(
            store,
            customer_id=args.customer,
            include_retired=args.include_retired,
            **cc.page_kwargs(args),
        ),
        ["id", "customer_id", "code", "instrument_type", "serial", "next_due_on", "status"],
    )
    parser = cc.add_list_leaf(instruments, "list instruments", listing)
    parser.add_argument("--customer", type=int)
    parser.add_argument("--include-retired", action="store_true")
    show = cc.fields_handler(lambda store, args: get_instrument(store, args.id))
    cc.add_id_leaf(instruments, "show", "show one instrument", show)
    retire = cc.fields_handler(
        lambda store, args: retire_instrument(store, actor=args.actor, instrument_id=args.id)
    )
    cc.add_id_leaf(instruments, "retire", "retire an instrument", retire, actor=True)
    timeline = cc.table_handler(
        lambda store, args: history.instrument_history(store, args.id),
        ["occurred_on", "kind", "reference", "detail"],
    )
    cc.add_id_leaf(instruments, "timeline", "instrument service timeline", timeline)
    gaps = cc.table_handler(
        lambda store, args: history.calibration_gaps(store, args.id),
        ["previous_on", "next_on", "gap_days", "interval_months", "late"],
    )
    cc.add_id_leaf(instruments, "gaps", "gaps between calibrations", gaps)
    advice = cc.fields_handler(lambda store, args: intervals.interval_advice(store, args.id))
    cc.add_id_leaf(instruments, "interval-advice", "interval adjustment advice", advice)
    fleet = cc.table_handler(
        lambda store, args: intervals.fleet_interval_advice(store),
        [
            "instrument_code",
            "current_months",
            "recommended_months",
            "action",
            "worst_ratio",
            "rationale",
        ],
    )
    cc.add_leaf(instruments, "interval-fleet", "interval advice for all instruments", fleet)
    cli_custody.register(instruments)
