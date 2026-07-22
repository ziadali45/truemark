"""Risk register CLI commands."""

import argparse

from truemark import cli_common as cc
from truemark import risks


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    group = cc.add_group(subparsers, "risk", "risk register")
    create = cc.add_create_leaf(
        group,
        "record a risk",
        cc.producer(
            risks.create_risk,
            "actor code title category likelihood impact owner mitigation? review_on",
        ),
        ("--code", "--title", "--category", "--owner"),
    )
    create.add_argument("--likelihood", type=int, required=True)
    create.add_argument("--impact", type=int, required=True)
    cc.add_flags(create, optional=("--mitigation", "--review-on"))
    listing = cc.add_table_leaf(
        group,
        "list",
        "risks by score",
        lambda store, args: [
            {**risk._asdict(), "score": risk.score, "band": risk.band}
            for risk in risks.list_risks(store, status=args.status, category=args.category)
        ],
        cc.cols("id code title category likelihood impact score band owner status review_on"),
    )
    cc.add_flags(listing, optional=("--status", "--category"))
    status = cc.add_id_leaf(
        group,
        "status",
        "set risk status",
        cc.fields_handler(cc.producer(risks.set_risk_status, "actor risk_id:id status review_on")),
        actor=True,
        flags=("--status",),
    )
    status.add_argument("--review-on")
    cc.add_table_leaf(
        group,
        "overdue-reviews",
        "risks past review date",
        cc.producer(risks.overdue_reviews, "as_of@"),
        cc.cols("id code title owner review_on status"),
        as_of=True,
    )
    cc.add_leaf(
        group,
        "summary",
        "risk counts by status and band",
        cc.fields_handler(cc.producer(risks.risk_summary, "")),
    )
