"""Nonconformance CLI commands."""

import argparse

from truemark.cli_common import add_group, add_leaf
from truemark.nonconformances import (
    list_nonconformances,
    open_nonconformance,
    parse_severity,
)
from truemark.render import render_fields, render_table
from truemark.store import Store


def _open(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    nc = open_nonconformance(
        store,
        actor=args.actor,
        job_id=args.job,
        code=args.code,
        severity=parse_severity(args.severity),
        description=args.description,
        opened_on=args.opened_on,
    )
    return nc, render_fields(nc)


def _list(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    items = list_nonconformances(store, job_id=args.job, open_only=args.open_only)
    return items, render_table(items, ["id", "job_id", "code", "severity", "status", "opened_on"])


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    group = add_group(subparsers, "nonconformance", "nonconformances")
    parser = add_leaf(group, "open", "open a nonconformance", _open, actor=True)
    parser.add_argument("--job", type=int, required=True)
    parser.add_argument("--code", required=True)
    parser.add_argument("--severity", required=True, help="minor, major or critical")
    parser.add_argument("--description", required=True)
    parser.add_argument("--opened-on", required=True, help="YYYY-MM-DD")
    parser = add_leaf(group, "list", "list nonconformances", _list)
    parser.add_argument("--job", type=int)
    parser.add_argument("--open-only", action="store_true")
