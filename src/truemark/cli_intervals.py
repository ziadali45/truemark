"""Calibration interval review CLI commands."""

import argparse

from truemark import cli_common as cc
from truemark.interval_decisions import decide_review, history_summary
from truemark.interval_history import list_reviews, record_review


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    group = cc.add_group(subparsers, "interval", "calibration interval reviews")
    review = cc.fields_handler(
        lambda store, args: record_review(
            store,
            actor=args.actor,
            code=args.code,
            instrument_id=args.instrument,
            reviewed_on=args.on,
        )
    )
    parser = cc.add_leaf(
        group, "review", "freeze interval advice as a review", review, actor=True, on=True
    )
    cc.add_flags(parser, ("--code",))
    cc.add_id_arg(parser, "--instrument", required=True)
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
    parser = cc.add_list_leaf(group, "list interval reviews", listing)
    cc.add_id_arg(parser, "--instrument")
    parser.add_argument("--decision")
    parser = cc.add_transition_leaf(
        group,
        "decide",
        "apply or reject a review",
        lambda store, args: decide_review(
            store,
            actor=args.actor,
            review_id=args.id,
            decision=args.decision,
            decided_on=args.on,
            note=args.note,
        ),
    )
    parser.add_argument("--decision", required=True, help="applied or rejected")
    cc.add_note(parser)
    history = cc.fields_handler(lambda store, args: history_summary(store, args.id))
    cc.add_id_leaf(group, "history", "interval change history for an instrument", history)
