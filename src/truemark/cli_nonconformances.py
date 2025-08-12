"""Nonconformance CLI commands."""

import argparse

from truemark import cli_common as cc
from truemark.nonconformances import (
    close_nonconformance,
    list_nonconformances,
    open_nonconformance,
    parse_severity,
)


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    group = cc.add_group(subparsers, "nonconformance", "nonconformances")
    cc.add_leaf(
        group,
        "open",
        "open a nonconformance",
        cc.fields_handler(
            lambda store, args: open_nonconformance(
                store,
                actor=args.actor,
                job_id=args.job,
                code=args.code,
                severity=parse_severity(args.severity),
                description=args.description,
                opened_on=args.opened_on,
            )
        ),
        actor=True,
        required_ids=("--job",),
        flags=("--code", "--severity", "--description", "--opened-on"),
    )
    listing = cc.add_leaf(
        group,
        "list",
        "list nonconformances",
        cc.table_handler(
            lambda store, args: list_nonconformances(
                store, job_id=args.job, open_only=args.open_only, **cc.page_kwargs(args)
            ),
            cc.cols("id job_id code severity status opened_on"),
        ),
        paged=True,
        ids=("--job",),
    )
    listing.add_argument("--open-only", action="store_true")
    cc.add_id_leaf(
        group,
        "close",
        "close a nonconformance",
        cc.fields_handler(
            lambda store, args: close_nonconformance(
                store,
                actor=args.actor,
                nc_id=args.id,
                resolution=args.resolution,
                closed_on=args.closed_on,
            )
        ),
        actor=True,
        flags=("--resolution", "--closed-on"),
    )
