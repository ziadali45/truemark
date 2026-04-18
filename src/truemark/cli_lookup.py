"""Public lookup rate-limit CLI leaves, on the certificate group.

The guarded lookup is the public surface: per-source rolling
window, every attempt logged, blocked attempts recorded without
extending the window. Sources, attempts and resets are the
review surface behind it; a reset clears one source's window
while keeping its history, and needs a named actor and reason.
``--now`` defaults to the current local time and exists so a
review can replay a window exactly as it stood.
"""

import argparse
from datetime import datetime

from truemark import cli_common as cc
from truemark import verification_rate_limit as rate_limit
from truemark.store import Store


def _now(args: argparse.Namespace) -> str:
    return args.now or datetime.now().isoformat(timespec="seconds")


def _guarded(store: Store, args: argparse.Namespace) -> object:
    return rate_limit.guarded_public_lookup(
        store,
        source=args.source,
        number=args.number,
        now=_now(args),
        limit=args.limit,
        window_minutes=args.window_minutes,
    )


def _sources(store: Store, args: argparse.Namespace) -> list[rate_limit.SourceStats]:
    return rate_limit.lookup_source_stats(
        store, now=_now(args), limit=args.limit, window_minutes=args.window_minutes
    )


def _reset(store: Store, args: argparse.Namespace) -> rate_limit.LookupReset:
    return rate_limit.reset_lookup_source(
        store, actor=args.actor, source=args.source, now=_now(args), reason=args.reason
    )


def _window_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--now", help="ISO datetime (default: current local time)")
    parser.add_argument(
        "--limit", type=int, default=rate_limit.DEFAULT_LIMIT, help="attempts per window"
    )
    parser.add_argument(
        "--window-minutes",
        type=int,
        default=rate_limit.DEFAULT_WINDOW_MINUTES,
        help="rolling window length in minutes (1-1440)",
    )


def register_lookup(group: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    """Guarded lookup, source stats, history and reset leaves."""
    leaves = cc.register_leaves(
        group,
        [
            cc.leaf(
                "guarded-lookup",
                "public certificate lookup under the per-source rate limit",
                _guarded,
                flags=("--source", "--number"),
            ),
            cc.leaf(
                "lookup-reset",
                "clear one lookup source window, keeping its history",
                _reset,
                actor=True,
                flags=("--source", "--reason"),
                optional_flags=("--now",),
            ),
        ],
    )
    _window_arguments(leaves["guarded-lookup"])
    tables = cc.register_tables(
        group,
        [
            cc.table(
                "lookup-sources",
                "lookup sources in the current window, busiest first",
                _sources,
                "source_key attempts_in_window unknown_in_window blocked_in_window limit blocked",
            ),
            cc.table(
                "lookup-attempts",
                "public lookup attempt history, newest first",
                lambda store, args: rate_limit.list_lookup_attempts(
                    store,
                    source=args.source,
                    outcome=args.outcome,
                    **cc.page_kwargs(args),
                ),
                "id source_key number outcome attempted_at",
                paged=True,
                optional_flags=("--source", "--outcome"),
            ),
            cc.table(
                "lookup-resets",
                "lookup source reset history, newest first",
                lambda store, args: rate_limit.list_lookup_resets(
                    store, source=args.source, **cc.page_kwargs(args)
                ),
                "id source_key reset_at reset_by reason",
                paged=True,
                optional_flags=("--source",),
            ),
        ],
    )
    _window_arguments(tables["lookup-sources"])
