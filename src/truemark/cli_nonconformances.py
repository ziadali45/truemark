"""Nonconformance CLI commands."""

import argparse

from truemark import cli_common as cc
from truemark.nonconformances import (
    close_nonconformance,
    list_nonconformances,
    open_nonconformance,
    parse_severity,
)
from truemark.store import Store


def _open(store: Store, args: argparse.Namespace) -> object:
    return open_nonconformance(
        store,
        actor=args.actor,
        job_id=args.job,
        code=args.code,
        severity=parse_severity(args.severity),
        description=args.description,
        opened_on=args.opened_on,
    )


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    group = cc.add_group(subparsers, "nonconformance", "nonconformances")
    parser = cc.add_leaf(
        group, "open", "open a nonconformance", cc.fields_handler(_open), actor=True
    )
    parser.add_argument("--job", type=int, required=True)
    parser.add_argument("--code", required=True)
    parser.add_argument("--severity", required=True, help="minor, major or critical")
    parser.add_argument("--description", required=True)
    parser.add_argument("--opened-on", required=True, help="YYYY-MM-DD")
    listing = cc.table_handler(
        lambda store, args: list_nonconformances(
            store, job_id=args.job, open_only=args.open_only, **cc.page_kwargs(args)
        ),
        ["id", "job_id", "code", "severity", "status", "opened_on"],
    )
    parser = cc.add_list_leaf(group, "list nonconformances", listing)
    parser.add_argument("--job", type=int)
    parser.add_argument("--open-only", action="store_true")
    close = cc.fields_handler(
        lambda store, args: close_nonconformance(
            store,
            actor=args.actor,
            nc_id=args.id,
            resolution=args.resolution,
            closed_on=args.closed_on,
        )
    )
    parser = cc.add_id_leaf(group, "close", "close a nonconformance", close, actor=True)
    parser.add_argument("--resolution", required=True)
    parser.add_argument("--closed-on", required=True, help="YYYY-MM-DD")
