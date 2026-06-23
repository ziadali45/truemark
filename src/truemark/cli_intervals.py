"""Calibration interval review CLI commands."""

import argparse

from truemark import cli_common as cc
from truemark.interval_decisions import decide_review, history_summary
from truemark.interval_history import list_reviews, record_review


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    group = cc.add_group(subparsers, "interval", "calibration interval reviews")
    review = cc.fields_handler(
        cc.producer(record_review, "actor code instrument_id:instrument reviewed_on:on")
    )
    parser = cc.add_leaf(
        group,
        "review",
        "freeze interval advice as a review",
        review,
        actor=True,
        on=True,
        required_ids=("--instrument",),
        flags=("--code",),
    )
    listing = cc.table_handler(
        lambda store, args: list_reviews(
            store,
            instrument_id=args.instrument,
            decision=args.decision,
            **cc.page_kwargs(args),
        ),
        cc.cols(
            "id code instrument_id reviewed_on current_months recommended_months "
            "action worst_ratio decision"
        ),
    )
    parser = cc.add_list_leaf(group, "list interval reviews", listing, ids=("--instrument",))
    parser.add_argument("--decision")
    parser = cc.add_transition_leaf(
        group,
        "decide",
        "apply or reject a review",
        cc.producer(decide_review, "actor review_id:id decision decided_on:on note"),
        note=True,
    )
    parser.add_argument("--decision", required=True, help="applied or rejected")
    history = cc.fields_handler(cc.producer(history_summary, "instrument_id:id"))
    cc.add_id_leaf(group, "history", "interval change history for an instrument", history)
