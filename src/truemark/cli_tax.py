"""Sales tax CLI commands."""

import argparse

from truemark import cli_common as cc
from truemark import tax
from truemark.store import Store


def _rate(store: Store, args: argparse.Namespace) -> dict[str, object]:
    if args.rate is None:
        return {"tax_rate_pct": tax.tax_rate(store)}
    return {"tax_rate_pct": tax.set_tax_rate(store, actor=args.actor, rate_pct=args.rate)}


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    group = cc.add_group(subparsers, "tax", "sales tax settings")
    parser = cc.add_leaf(
        group, "rate", "show or set the sales tax rate", cc.fields_handler(_rate), actor=True
    )
    parser.add_argument("--rate", help="percent, e.g. 14 or 7.5; omit to show")
