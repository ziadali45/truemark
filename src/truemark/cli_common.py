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

from truemark.cli_producer import check_spec_against_signature, parse_producer_spec
from truemark.dates import parse_date
from truemark.money import parse_cents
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
    as_of: bool = False,
    on: bool = False,
    status: bool = False,
    paged: bool = False,
    note: bool = False,
    within_days: int | None = None,
    procedure: bool = False,
    active_only: bool = False,
    ids: tuple[str, ...] = (),
    required_ids: tuple[str, ...] = (),
    flags: tuple[str, ...] = (),
    optional_flags: tuple[str, ...] = (),
    raw_handler: RawHandler | None = None,
) -> argparse.ArgumentParser:
    parser = subparsers.add_parser(name, help=help_text)
    parser.add_argument("--json", action="store_true", help="emit JSON instead of text")
    if actor:
        parser.add_argument("--actor", required=True, help="who is making this change")
    if as_of:
        parser.add_argument("--as-of", help="YYYY-MM-DD (default today)")
    if on:
        parser.add_argument("--on", required=True, help="YYYY-MM-DD")
    if status:
        parser.add_argument("--status", help="only rows in this status")
    if paged:
        parser.add_argument("--limit", type=int, default=50, help="page size (1-500)")
        parser.add_argument("--offset", type=int, default=0, help="rows to skip")
    if note:
        parser.add_argument("--note")
    if within_days is not None:
        parser.add_argument(
            "--within-days", type=int, default=within_days, help="look-ahead window"
        )
    if procedure:
        parser.add_argument("--procedure", type=int, required=True, help="procedure id")
    if active_only:
        parser.add_argument("--active-only", action="store_true", help="hide inactive rows")
    for flag in required_ids:
        parser.add_argument(flag, type=int, required=True, help=f"{flag[2:]} id")
    for flag in ids:
        parser.add_argument(flag, type=int, help=f"{flag[2:]} id")
    for flag in flags:
        parser.add_argument(flag, required=True)
    for flag in optional_flags:
        parser.add_argument(flag)
    parser.set_defaults(handler=handler, raw_handler=raw_handler)
    return parser


def fields_outcome(entity: Any) -> tuple[object, str]:
    """Single-object outcome: the entity as payload, fields as text."""
    return entity, render_fields(entity)


def table_outcome(rows: list[Any], columns: list[str]) -> tuple[object, str]:
    """List outcome: the rows as payload, a table as text."""
    return rows, render_table(rows, columns)


def cols(spec: str) -> list[str]:
    """Table columns from a space-separated spec, e.g. ``cols("code name")``."""
    return spec.split()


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
    **opts: Any,
) -> argparse.ArgumentParser:
    """Leaf taking a positional integer id, the common show/act shape."""
    parser = add_leaf(subparsers, name, help_text, handler, **opts)
    parser.add_argument("id", type=int)
    return parser


_POINT_FIELDS = ("label", "nominal", "unit", "tolerance_plus", "tolerance_minus", "uncertainty")


def add_point_arguments(parser: argparse.ArgumentParser) -> None:
    """Point specification arguments shared by measurement and template points."""
    for field in _POINT_FIELDS:
        parser.add_argument(f"--{field.replace('_', '-')}", required=True)


def point_kwargs(args: argparse.Namespace) -> dict[str, str]:
    return {field: getattr(args, field) for field in _POINT_FIELDS}


def page_kwargs(args: argparse.Namespace) -> dict[str, int]:
    return {"limit": args.limit, "offset": args.offset}


def add_list_leaf(
    subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]",
    help_text: str,
    handler: Handler,
    **opts: Any,
) -> argparse.ArgumentParser:
    """A ``list`` leaf with pagination arguments already registered."""
    return add_leaf(subparsers, "list", help_text, handler, paged=True, **opts)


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


def as_of_text(args: argparse.Namespace) -> str:
    """The ``--as-of`` value as ISO text, defaulting to today."""
    return as_of_date(args).isoformat()


def add_date_range(parser: argparse.ArgumentParser) -> None:
    """Required ``--from``/``--to`` pair for period reports."""
    parser.add_argument("--from", dest="start", required=True, help="YYYY-MM-DD")
    parser.add_argument("--to", dest="end", required=True, help="YYYY-MM-DD")


def date_range(args: argparse.Namespace) -> tuple[date, date]:
    return parse_date("from", args.start), parse_date("to", args.end)


def add_transition_leaf(
    subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]",
    verb: str,
    help_text: str,
    produce: Callable[[Store, argparse.Namespace], Any],
    *,
    on: bool = True,
    note: bool = False,
    note_required: bool = False,
) -> argparse.ArgumentParser:
    """Id + actor + optional --on/--note leaf for lifecycle transitions."""
    parser = add_id_leaf(
        subparsers, verb, help_text, fields_handler(produce), actor=True, on=on, note=note
    )
    if note_required:
        parser.add_argument("--note", required=True)
    return parser


def add_id_arg(parser: argparse.ArgumentParser, flag: str, *, required: bool = False) -> None:
    parser.add_argument(flag, type=int, required=required, help=f"{flag[2:]} id")


def add_flags(
    parser: argparse.ArgumentParser,
    required: tuple[str, ...] = (),
    optional: tuple[str, ...] = (),
) -> argparse.ArgumentParser:
    """Plain value flags, required ones first."""
    for flag in required:
        parser.add_argument(flag, required=True)
    for flag in optional:
        parser.add_argument(flag)
    return parser


def add_create_leaf(
    subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]",
    help_text: str,
    produce: Callable[[Store, argparse.Namespace], Any],
    required_flags: tuple[str, ...],
) -> argparse.ArgumentParser:
    """Actor create leaf whose required flags are plain value options."""
    parser = add_leaf(subparsers, "create", help_text, fields_handler(produce), actor=True)
    return add_flags(parser, required_flags)


def add_listing_leaf(
    subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]",
    help_text: str,
    produce: Callable[[Store, argparse.Namespace], Any],
    columns: list[str],
    filter_flags: tuple[str, ...] = (),
) -> argparse.ArgumentParser:
    """Paginated table list leaf with optional plain filter flags."""
    parser = add_list_leaf(subparsers, help_text, table_handler(produce, columns))
    return add_flags(parser, (), filter_flags)


def _table_leaf_factory(
    add: Callable[..., argparse.ArgumentParser],
) -> Callable[..., argparse.ArgumentParser]:
    """Table-report leaf over one registration helper.

    The plain and id-scoped variants differ only in which helper
    registers the leaf; ``opts`` are add_leaf's keyword arguments.
    """

    def add_table(
        subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]",
        verb: str,
        help_text: str,
        produce: Callable[[Store, argparse.Namespace], Any],
        columns: list[str],
        **opts: Any,
    ) -> argparse.ArgumentParser:
        return add(subparsers, verb, help_text, table_handler(produce, columns), **opts)

    return add_table


add_table_leaf = _table_leaf_factory(add_leaf)
add_id_table_leaf = _table_leaf_factory(add_id_leaf)


def add_show_leaf(
    subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]",
    help_text: str,
    getter: Callable[[Store, int], Any],
) -> argparse.ArgumentParser:
    """The ``show <id>`` leaf every entity group carries."""
    return add_id_leaf(
        subparsers, "show", help_text, fields_handler(lambda store, args: getter(store, args.id))
    )


# Table-driven registration: a group declares its leaves as data
# (verb, help, producer, options) instead of repeating the
# add_leaf/add_table_leaf call shape per verb. Producers are the
# same callables the single-leaf helpers wrap, and options are
# exactly add_leaf's keyword arguments, so behaviour is unchanged.
LeafSpec = tuple[str, str, Callable[[Store, argparse.Namespace], Any], dict[str, Any]]
TableSpec = tuple[str, str, Callable[[Store, argparse.Namespace], Any], str, dict[str, Any]]


def _register(
    subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]",
    entries: list[tuple[str, str, Handler, dict[str, Any]]],
    id_scoped: bool,
) -> dict[str, argparse.ArgumentParser]:
    """One registration loop for fields and table specs alike.

    A spec may carry its own ``id_scoped=True`` option, so a group
    mixing id-scoped and plain leaves registers in a single call
    instead of repeating the call per scope.
    """
    parsers: dict[str, argparse.ArgumentParser] = {}
    for verb, help_text, handler, raw_opts in entries:
        opts = dict(raw_opts)
        scoped = bool(opts.pop("id_scoped", id_scoped))
        add = add_id_leaf if scoped else add_leaf
        parsers[verb] = add(subparsers, verb, help_text, handler, **opts)
    return parsers


def register_leaves(
    subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]",
    specs: list[LeafSpec],
    *,
    id_scoped: bool = False,
) -> dict[str, argparse.ArgumentParser]:
    """Register fields leaves from specs; returns parsers by verb."""
    entries = [
        (verb, help_text, fields_handler(produce), opts) for verb, help_text, produce, opts in specs
    ]
    return _register(subparsers, entries, id_scoped)


def register_tables(
    subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]",
    specs: list[TableSpec],
    *,
    id_scoped: bool = False,
) -> dict[str, argparse.ArgumentParser]:
    """Register table leaves from specs; returns parsers by verb."""
    entries = [
        (verb, help_text, table_handler(produce, cols(columns)), opts)
        for verb, help_text, produce, columns, opts in specs
    ]
    return _register(subparsers, entries, id_scoped)


def leaf(
    verb: str, help_text: str, produce: Callable[[Store, argparse.Namespace], Any], **opts: Any
) -> LeafSpec:
    """One fields-leaf spec for register_leaves."""
    return verb, help_text, produce, opts


def transition(
    verb: str, help_text: str, produce: Callable[[Store, argparse.Namespace], Any], **opts: Any
) -> LeafSpec:
    """Id + actor + --on leaf spec, the lifecycle-transition shape."""
    merged = {"actor": True, "on": True, "id_scoped": True, **opts}
    return leaf(verb, help_text, produce, **merged)


def actor_leaf(
    verb: str, help_text: str, produce: Callable[[Store, argparse.Namespace], Any], **opts: Any
) -> LeafSpec:
    """Id + actor leaf spec, for actions on one record by a named actor."""
    return leaf(verb, help_text, produce, actor=True, id_scoped=True, **opts)


def show_leaf(
    verb: str, help_text: str, produce: Callable[[Store, argparse.Namespace], Any], **opts: Any
) -> LeafSpec:
    """Id-only leaf spec, the show-one-record shape."""
    return leaf(verb, help_text, produce, id_scoped=True, **opts)


def table(
    verb: str,
    help_text: str,
    produce: Callable[[Store, argparse.Namespace], Any],
    columns: str,
    **opts: Any,
) -> TableSpec:
    """One table-leaf spec for register_tables."""
    return verb, help_text, produce, columns, opts


def producer(fn: Callable[..., Any], spec: str) -> Callable[[Store, argparse.Namespace], Any]:
    """Producer from a kwarg spec: ``kwarg[:attr][?|~default]`` tokens.

    Replaces the hand-written fields-dict producer each CLI group
    used to carry: ``note?`` passes '' when absent, ``source~recorded``
    passes the default, ``customer_id:customer`` renames the argument,
    and ``active=false`` passes a constant the leaf itself decides.
    A trailing ``$`` parses a dollar amount into cents and ``#``
    parses an integer; ``$?``/``#?`` pass None when the flag is
    absent, for optional money and count arguments. A trailing
    ``@`` passes an as-of date defaulting to today, replacing
    the one-line wrapper each report leaf used to carry;
    ``!`` does the same as a date object for older reports. The
    spec is parsed and checked against ``fn``'s signature here.
    """
    tokens = parse_producer_spec(spec)
    check_spec_against_signature(fn, tokens, spec)

    def produce(store: Store, args: argparse.Namespace) -> Any:
        fields: dict[str, Any] = {}
        for token in tokens:
            if token.attr == "":
                fields[token.kwarg] = token.constant
                continue
            value = getattr(args, token.attr)
            if token.convert == "$":
                value = parse_cents(token.attr, value) if value else None
            elif token.convert == "#":
                value = int(value) if value not in (None, "") else None
            elif token.convert == "@":
                value = value or date.today().isoformat()
            elif token.convert == "!":
                value = date.fromisoformat(value) if value else date.today()
            if token.convert:
                if value is None and token.fallback:
                    value = int(token.fallback)
                fields[token.kwarg] = value
            elif token.fallback or token.optional:
                fields[token.kwarg] = value or token.fallback
            else:
                fields[token.kwarg] = value
        return fn(store, **fields)

    return produce


def tables(
    subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]",
    *specs: TableSpec,
    id_scoped: bool = False,
) -> dict[str, argparse.ArgumentParser]:
    """Variadic register_tables: specs as arguments, not a list."""
    return register_tables(subparsers, list(specs), id_scoped=id_scoped)


def leaves(
    subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]",
    *specs: LeafSpec,
    id_scoped: bool = False,
) -> dict[str, argparse.ArgumentParser]:
    """Variadic register_leaves: specs as arguments, not a list."""
    return register_leaves(subparsers, list(specs), id_scoped=id_scoped)
