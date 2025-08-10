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
        instruments,
        "create",
        "register an instrument",
        cc.fields_handler(_create),
        actor=True,
        required_ids=("--customer",),
        flags=("--code", "--description", "--serial"),
        optional_flags=("--type", "--manufacturer", "--model", "--last-calibrated-on"),
    )
    parser.add_argument("--interval-months", type=int, required=True)
    listing = cc.add_leaf(
        instruments,
        "list",
        "list instruments",
        cc.table_handler(
            lambda store, args: list_instruments(
                store,
                customer_id=args.customer,
                include_retired=args.include_retired,
                **cc.page_kwargs(args),
            ),
            cc.cols("id customer_id code instrument_type serial next_due_on status"),
        ),
        paged=True,
        ids=("--customer",),
    )
    listing.add_argument("--include-retired", action="store_true")
    cc.add_show_leaf(instruments, "show one instrument", get_instrument)
    cc.add_transition_leaf(
        instruments,
        "retire",
        "retire an instrument",
        lambda store, args: retire_instrument(store, actor=args.actor, instrument_id=args.id),
        on=False,
    )
    cc.add_id_table_leaf(
        instruments,
        "timeline",
        "instrument service timeline",
        lambda store, args: history.instrument_history(store, args.id),
        cc.cols("occurred_on kind reference detail"),
    )
    cc.add_id_table_leaf(
        instruments,
        "gaps",
        "gaps between calibrations",
        lambda store, args: history.calibration_gaps(store, args.id),
        cc.cols("previous_on next_on gap_days interval_months late"),
    )
    cc.add_id_leaf(
        instruments,
        "interval-advice",
        "interval adjustment advice",
        cc.fields_handler(lambda store, args: intervals.interval_advice(store, args.id)),
    )
    cc.add_table_leaf(
        instruments,
        "interval-fleet",
        "interval advice for all instruments",
        lambda store, args: intervals.fleet_interval_advice(store),
        cc.cols("instrument_code current_months recommended_months action worst_ratio rationale"),
    )
    cli_custody.register(instruments)
