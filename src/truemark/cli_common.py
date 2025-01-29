"""Shared CLI plumbing: leaf registration and handler signatures.

Most handlers receive an open store. A raw handler receives only the
parsed arguments, for commands that must not open the target database
first (restore replaces the file; opening it would migrate or lock the
very database being replaced).
"""

import argparse
from collections.abc import Callable
from datetime import date
from typing import Any

from truemark.dates import parse_date
from truemark.render import render_fields, render_table
from truemark.store import Store

Handler = Callable[[Store, argparse.Namespace], tuple[object, str]]
RawHandler = Callable[[argparse.Namespace], tuple[object, str]]


def add_leaf(
    subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]",
    name: str,
    help_text: str,
    handler: Handler | None,
    *,
    actor: bool = False,
    raw_handler: RawHandler | None = None,
) -> argparse.ArgumentParser:
    parser = subparsers.add_parser(name, help=help_text)
    parser.add_argument("--json", action="store_true", help="emit JSON instead of text")
    if actor:
        parser.add_argument("--actor", required=True, help="who is making this change")
    parser.set_defaults(handler=handler, raw_handler=raw_handler)
    return parser


def fields_outcome(entity: Any) -> tuple[object, str]:
    """Single-object outcome: the entity as payload, fields as text."""
    return entity, render_fields(entity)


def table_outcome(rows: list[Any], columns: list[str]) -> tuple[object, str]:
    """List outcome: the rows as payload, a table as text."""
    return rows, render_table(rows, columns)


def fields_handler(produce: Callable[[Store, argparse.Namespace], Any]) -> Handler:
    """Handler for a single-object command: produce it, render fields."""

    def handler(store: Store, args: argparse.Namespace) -> tuple[object, str]:
        return fields_outcome(produce(store, args))

    return handler


def table_handler(
    produce: Callable[[Store, argparse.Namespace], list[Any]], columns: list[str]
) -> Handler:
    """Handler for a read-only report: produce rows, render as a table."""

    def handler(store: Store, args: argparse.Namespace) -> tuple[object, str]:
        return table_outcome(produce(store, args), columns)

    return handler


def add_id_leaf(
    subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]",
    name: str,
    help_text: str,
    handler: Handler,
    *,
    actor: bool = False,
) -> argparse.ArgumentParser:
    """Leaf taking a positional integer id, the common show/act shape."""
    parser = add_leaf(subparsers, name, help_text, handler, actor=actor)
    parser.add_argument("id", type=int)
    return parser


def add_point_arguments(parser: argparse.ArgumentParser) -> None:
    """Point specification arguments shared by measurement and template points."""
    parser.add_argument("--label", required=True)
    parser.add_argument("--nominal", required=True)
    parser.add_argument("--unit", required=True)
    parser.add_argument("--tolerance-plus", required=True)
    parser.add_argument("--tolerance-minus", required=True)
    parser.add_argument("--uncertainty", required=True)


def point_kwargs(args: argparse.Namespace) -> dict[str, str]:
    return {
        "label": args.label,
        "nominal": args.nominal,
        "unit": args.unit,
        "tolerance_plus": args.tolerance_plus,
        "tolerance_minus": args.tolerance_minus,
        "uncertainty": args.uncertainty,
    }


def add_pagination(parser: argparse.ArgumentParser) -> None:
    """Page arguments for list commands; default page size 50."""
    parser.add_argument("--limit", type=int, default=50, help="page size (1-500)")
    parser.add_argument("--offset", type=int, default=0, help="rows to skip")


def page_kwargs(args: argparse.Namespace) -> dict[str, int]:
    return {"limit": args.limit, "offset": args.offset}


def add_list_leaf(
    subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]",
    help_text: str,
    handler: Handler,
) -> argparse.ArgumentParser:
    """A ``list`` leaf with pagination arguments already registered."""
    parser = add_leaf(subparsers, "list", help_text, handler)
    add_pagination(parser)
    return parser


def add_group(
    subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]",
    name: str,
    help_text: str,
) -> "argparse._SubParsersAction[argparse.ArgumentParser]":
    parser = subparsers.add_parser(name, help=help_text)
    return parser.add_subparsers(dest=f"{name}_command", required=True)


def as_of_date(args: argparse.Namespace) -> date:
    """The ``--as-of`` value as a date, defaulting to today."""
    return parse_date("as_of", args.as_of) if args.as_of else date.today()


def add_as_of(parser: argparse.ArgumentParser) -> argparse.ArgumentParser:
    parser.add_argument("--as-of", help="YYYY-MM-DD (default today)")
    return parser


def add_date_range(parser: argparse.ArgumentParser) -> None:
    """Required ``--from``/``--to`` pair for period reports."""
    parser.add_argument("--from", dest="start", required=True, help="YYYY-MM-DD")
    parser.add_argument("--to", dest="end", required=True, help="YYYY-MM-DD")


def date_range(args: argparse.Namespace) -> tuple[date, date]:
    return parse_date("from", args.start), parse_date("to", args.end)
