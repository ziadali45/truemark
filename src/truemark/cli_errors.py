"""Error-tracking CLI commands: inspect and prune the failure log."""

import argparse
from typing import Any

from truemark import cli_common as cc
from truemark import error_events as errors
from truemark.store import Store

Args = argparse.Namespace


def _list(store: Store, args: Args) -> list[errors.ErrorEvent]:
    return errors.list_error_events(
        store,
        code=args.code,
        command=args.command_filter,
        actor=args.actor_filter,
        exit_code=args.exit_code,
        since=args.since,
        until=args.until,
        **cc.page_kwargs(args),
    )


def _summary(store: Store, args: Args) -> list[errors.ErrorSummaryRow]:
    return errors.error_summary(store, by=args.by or "code", since=args.since)


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    group = cc.add_group(subparsers, "error", "structured error event log")
    columns = "id code command actor exit_code occurred_at"
    listing = cc.table_handler(_list, cc.cols(columns))
    parser = cc.add_list_leaf(group, "list recorded failures, newest first", listing)
    for flag in ("--code", "--since", "--until"):
        parser.add_argument(flag)
    parser.add_argument("--command-filter", dest="command_filter")
    parser.add_argument("--actor-filter", dest="actor_filter")
    parser.add_argument("--exit-code", type=int, choices=[1, 2])
    cc.add_show_leaf(group, "show one recorded failure", errors.get_error_event)
    summary = cc.table_handler(_summary, cc.cols("key events first_seen last_seen"))
    parser = cc.add_leaf(group, "summary", "failure counts by one dimension", summary)
    parser.add_argument("--by", choices=list(errors.SUMMARY_DIMENSIONS), default="code")
    parser.add_argument("--since", help="YYYY-MM-DD")
    prune: dict[str, Any] = {"actor": True, "flags": ("--before",)}
    produce = cc.producer(errors.prune_error_events, "actor before")
    cc.register_leaves(group, [cc.leaf("prune", "delete events before a day", produce, **prune)])
