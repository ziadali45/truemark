"""Reference standard CLI commands."""

import argparse

from truemark.cli_common import add_group, add_leaf
from truemark.dates import optional_date
from truemark.render import render_fields, render_table
from truemark.standards import (
    create_standard,
    get_standard,
    list_standards,
    retire_standard,
)
from truemark.store import Store


def _create(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    standard = create_standard(
        store,
        actor=args.actor,
        code=args.code,
        name=args.name,
        serial=args.serial,
        traceability_ref=args.traceability,
        calibrated_on=args.calibrated_on,
        expires_on=args.expires_on,
        uncertainty=args.uncertainty,
        unit=args.unit,
    )
    return standard, render_fields(standard)


def _list(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    standards = list_standards(
        store, expiring_before=optional_date("expiring_before", args.expiring_before)
    )
    return standards, render_table(
        standards, ["id", "code", "name", "expires_on", "uncertainty", "unit", "active"]
    )


def _show(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    standard = get_standard(store, args.id)
    return standard, render_fields(standard)


def _retire(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    standard = retire_standard(store, actor=args.actor, standard_id=args.id)
    return standard, render_fields(standard)


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    standards = add_group(subparsers, "standard", "reference standards")
    parser = add_leaf(standards, "create", "register a reference standard", _create, actor=True)
    parser.add_argument("--code", required=True)
    parser.add_argument("--name", required=True)
    parser.add_argument("--serial", required=True)
    parser.add_argument("--traceability", required=True, help="traceability certificate ref")
    parser.add_argument("--calibrated-on", required=True, help="YYYY-MM-DD")
    parser.add_argument("--expires-on", required=True, help="YYYY-MM-DD")
    parser.add_argument("--uncertainty", required=True)
    parser.add_argument("--unit", required=True)
    parser = add_leaf(standards, "list", "list reference standards", _list)
    parser.add_argument("--expiring-before", help="only standards expiring by YYYY-MM-DD")
    parser = add_leaf(standards, "show", "show one reference standard", _show)
    parser.add_argument("id", type=int)
    parser = add_leaf(standards, "retire", "retire a reference standard", _retire, actor=True)
    parser.add_argument("id", type=int)
