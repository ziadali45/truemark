"""Instrument CLI commands."""

import argparse

from truemark import cli_common as cc
from truemark import cli_custody, history, instrument_criticality, instrument_risk, intervals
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


def _assess(store: Store, args: argparse.Namespace) -> object:
    return instrument_criticality.assess_criticality(
        store,
        actor=args.actor,
        instrument_id=args.id,
        criticality_class=args.criticality_class,
        rationale=args.rationale,
        assessed_on=args.on,
        review_due_on=args.review_due_on,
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
    cc.register_tables(
        instruments,
        [
            cc.table(
                "timeline",
                "instrument service timeline",
                lambda store, args: history.instrument_history(store, args.id),
                "occurred_on kind reference detail",
            ),
            cc.table(
                "gaps",
                "gaps between calibrations",
                lambda store, args: history.calibration_gaps(store, args.id),
                "previous_on next_on gap_days interval_months late",
            ),
        ],
        id_scoped=True,
    )
    cc.register_leaves(
        instruments,
        [
            cc.leaf(
                "interval-advice",
                "interval adjustment advice",
                lambda store, args: intervals.interval_advice(store, args.id),
            ),
            cc.leaf(
                "criticality",
                "assess instrument criticality",
                _assess,
                actor=True,
                on=True,
                flags=("--criticality-class", "--rationale"),
                optional_flags=("--review-due-on",),
            ),
            cc.leaf(
                "risk",
                "instrument risk score and factors",
                lambda store, args: instrument_risk.instrument_risk(
                    store, args.id, as_of=cc.as_of_date(args)
                ),
                as_of=True,
            ),
        ],
        id_scoped=True,
    )
    cc.register_tables(
        instruments,
        [
            cc.table(
                "interval-fleet",
                "interval advice for all instruments",
                lambda store, args: intervals.fleet_interval_advice(store),
                "instrument_code current_months recommended_months action worst_ratio rationale",
            ),
            cc.table(
                "review-queue",
                "instruments by descending risk score",
                lambda store, args: instrument_risk.review_queue(
                    store, as_of=cc.as_of_date(args), limit=args.limit
                ),
                "instrument_code criticality_class score band next_due_on overdue_days"
                " review_due_on review_overdue factors",
                as_of=True,
                paged=True,
            ),
            cc.table(
                "reviews-due",
                "criticality reviews now due",
                lambda store, args: instrument_criticality.reviews_due(
                    store, as_of=cc.as_of_date(args)
                ),
                "instrument_id criticality_class assessed_on assessed_by review_due_on",
                as_of=True,
            ),
        ],
    )
    cli_custody.register(instruments)
