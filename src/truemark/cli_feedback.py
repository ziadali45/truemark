"""Customer feedback CLI commands."""

import argparse

from truemark import cli_common as cc
from truemark import feedback


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    group = cc.add_group(subparsers, "feedback", "customer feedback")
    record = cc.fields_handler(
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
    )
    parser = cc.add_leaf(
        group,
        "record",
        "record customer feedback",
        record,
        actor=True,
        on=True,
        required_ids=("--customer",),
    )
    cc.add_flags(parser, ("--channel",))
    parser.add_argument("--score", type=int)
    parser.add_argument("--comment")
    parser.add_argument("--job", type=int)
    parser = cc.add_listing_leaf(
        group,
        "list customer feedback",
        lambda store, args: feedback.list_feedback(
            store, status=args.status, channel=args.channel, **cc.page_kwargs(args)
        ),
        cc.cols("id customer_id job_id received_on channel score comment status"),
        ("--status", "--channel"),
    )
    status = cc.fields_handler(
        lambda store, args: feedback.set_feedback_status(
            store,
            actor=args.actor,
            feedback_id=args.id,
            status=args.status,
            follow_up=args.follow_up or "",
        )
    )
    parser = cc.add_id_leaf(group, "status", "set feedback status", status, actor=True)
    cc.add_flags(parser, ("--status",))
    parser.add_argument("--follow-up")
    summary = cc.fields_handler(
        lambda store, args: feedback.feedback_summary(store, since=args.since, until=args.until)
    )
    parser = cc.add_leaf(group, "summary", "feedback summary for a period", summary)
    cc.add_flags(parser, ("--since", "--until"))
