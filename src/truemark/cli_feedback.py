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
            lambda store, args: feedback.record_feedback(
                store,
                actor=args.actor,
                customer_id=args.customer,
                received_on=args.on,
                channel=args.channel,
                score=args.score,
                comment=args.comment or "",
                job_id=args.job,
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
            lambda store, args: feedback.set_feedback_status(
                store,
                actor=args.actor,
                feedback_id=args.id,
                status=args.status,
                follow_up=args.follow_up or "",
            )
        ),
        actor=True,
        flags=("--status",),
    )
    status.add_argument("--follow-up")
    cc.add_leaf(
        group,
        "summary",
        "feedback summary for a period",
        cc.fields_handler(
            lambda store, args: feedback.feedback_summary(store, since=args.since, until=args.until)
        ),
        flags=("--since", "--until"),
    )
