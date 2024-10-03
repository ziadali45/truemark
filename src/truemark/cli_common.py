"""Shared CLI plumbing: leaf registration and handler signature."""

import argparse
from collections.abc import Callable

from truemark.store import Store

Handler = Callable[[Store, argparse.Namespace], tuple[object, str]]


def add_leaf(
    subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]",
    name: str,
    help_text: str,
    handler: Handler,
    *,
    actor: bool = False,
) -> argparse.ArgumentParser:
    parser = subparsers.add_parser(name, help=help_text)
    parser.add_argument("--json", action="store_true", help="emit JSON instead of text")
    if actor:
        parser.add_argument("--actor", required=True, help="who is making this change")
    parser.set_defaults(handler=handler)
    return parser


def add_group(
    subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]",
    name: str,
    help_text: str,
) -> "argparse._SubParsersAction[argparse.ArgumentParser]":
    parser = subparsers.add_parser(name, help=help_text)
    return parser.add_subparsers(dest=f"{name}_command", required=True)
