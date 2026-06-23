"""Customer feedback CLI commands."""

import argparse

from truemark import cli_common as cc
from truemark import feedback


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    group = cc.add_group(subparsers, "feedback", "customer feedback")
    record = cc.add_leaf(
        group,
        "record",
        "record customer feedback",
        cc.fields_handler(
            cc.producer(
                feedback.record_feedback,
                "actor customer_id:customer received_on:on channel score comment? job_id:job",
            )
        ),
        actor=True,
        on=True,
        required_ids=("--customer",),
        flags=("--channel",),
    )
    record.add_argument("--score", type=int)
    record.add_argument("--comment")
    record.add_argument("--job", type=int)
    cc.add_listing_leaf(
        group,
        "list customer feedback",
        lambda store, args: feedback.list_feedback(
            store, status=args.status, channel=args.channel, **cc.page_kwargs(args)
        ),
        cc.cols("id customer_id job_id received_on channel score comment status"),
        ("--status", "--channel"),
    )
    status = cc.add_id_leaf(
        group,
        "status",
        "set feedback status",
        cc.fields_handler(
            cc.producer(feedback.set_feedback_status, "actor feedback_id:id status follow_up?")
        ),
        actor=True,
        flags=("--status",),
    )
    status.add_argument("--follow-up")
    cc.add_leaf(
        group,
        "summary",
        "feedback summary for a period",
        cc.fields_handler(cc.producer(feedback.feedback_summary, "since until")),
        flags=("--since", "--until"),
    )
