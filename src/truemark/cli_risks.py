"""Risk register CLI commands."""

import argparse

from truemark import cli_common as cc
from truemark import risks


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    group = cc.add_group(subparsers, "risk", "risk register")
    create = cc.fields_handler(
        lambda store, args: risks.create_risk(
            store,
            actor=args.actor,
            code=args.code,
            title=args.title,
            category=args.category,
            likelihood=args.likelihood,
            impact=args.impact,
            owner=args.owner,
            mitigation=args.mitigation or "",
            review_on=args.review_on,
        )
    )
    parser = cc.add_leaf(group, "create", "record a risk", create, actor=True)
    cc.add_flags(parser, ("--code", "--title", "--category", "--owner"))
    parser.add_argument("--likelihood", type=int, required=True)
    parser.add_argument("--impact", type=int, required=True)
    parser.add_argument("--mitigation")
    parser.add_argument("--review-on")
    listing = cc.table_handler(
        lambda store, args: [
            {**risk._asdict(), "score": risk.score, "band": risk.band}
            for risk in risks.list_risks(store, status=args.status, category=args.category)
        ],
        cc.cols("id code title category likelihood impact score band owner status review_on"),
    )
    parser = cc.add_leaf(group, "list", "risks by score", listing)
    cc.add_status_filter(parser)
    parser.add_argument("--category")
    status = cc.fields_handler(
        lambda store, args: risks.set_risk_status(
            store,
            actor=args.actor,
            risk_id=args.id,
            status=args.status,
            review_on=args.review_on,
        )
    )
    parser = cc.add_id_leaf(group, "status", "set risk status", status, actor=True)
    cc.add_flags(parser, ("--status",))
    parser.add_argument("--review-on")
    overdue = cc.table_handler(
        lambda store, args: risks.overdue_reviews(store, as_of=cc.as_of_text(args)),
        cc.cols("id code title owner review_on status"),
    )
    parser = cc.add_leaf(group, "overdue-reviews", "risks past review date", overdue)
    cc.add_as_of(parser)
    summary = cc.fields_handler(lambda store, args: risks.risk_summary(store))
    cc.add_leaf(group, "summary", "risk counts by status and band", summary)
