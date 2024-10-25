"""Nonconformance CLI commands."""

import argparse

from truemark.cli_common import (
    add_group,
    add_id_leaf,
    add_leaf,
    add_pagination,
    fields_outcome,
    page_kwargs,
    table_outcome,
)
from truemark.nonconformances import (
    close_nonconformance,
    list_nonconformances,
    open_nonconformance,
    parse_severity,
)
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
    return fields_outcome(nc)


def _list(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    items = list_nonconformances(
        store, job_id=args.job, open_only=args.open_only, **page_kwargs(args)
    )
    return table_outcome(items, ["id", "job_id", "code", "severity", "status", "opened_on"])


def _close(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    nc = close_nonconformance(
        store,
        actor=args.actor,
        nc_id=args.id,
        resolution=args.resolution,
        closed_on=args.closed_on,
    )
    return fields_outcome(nc)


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
    add_pagination(parser)
    parser = add_id_leaf(group, "close", "close a nonconformance", _close, actor=True)
    parser.add_argument("--resolution", required=True)
    parser.add_argument("--closed-on", required=True, help="YYYY-MM-DD")
