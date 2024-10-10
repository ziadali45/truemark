"""Scheduling, summary and audit CLI commands."""

import argparse
from datetime import date

from truemark.cli_common import add_leaf
from truemark.dates import parse_date
from truemark.render import render_fields, render_table
from truemark.reports import lab_summary
from truemark.scheduling import due_instruments
from truemark.store import Store


def _due(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    as_of = parse_date("as_of", args.as_of) if args.as_of else date.today()
    items = due_instruments(store, as_of=as_of, within_days=args.within_days)
    return items, render_table(
        items,
        ["instrument_id", "code", "description", "next_due_on", "days_until_due", "overdue"],
    )


def _summary(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    as_of = parse_date("as_of", args.as_of) if args.as_of else date.today()
    summary = lab_summary(store, as_of=as_of)
    return summary, render_fields(summary)


def _audit(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    entries = store.list_audit(
        entity_type=args.entity_type, entity_id=args.entity_id, limit=args.limit
    )
    return entries, render_table(
        entries, ["id", "actor", "action", "entity_type", "entity_id", "detail"]
    )


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    parser = add_leaf(subparsers, "due", "instruments due for calibration", _due)
    parser.add_argument("--as-of", help="YYYY-MM-DD (default today)")
    parser.add_argument("--within-days", type=int, default=30)
    parser = add_leaf(subparsers, "summary", "laboratory summary", _summary)
    parser.add_argument("--as-of", help="YYYY-MM-DD (default today)")
    parser = add_leaf(subparsers, "audit", "audit trail", _audit)
    parser.add_argument("--entity-type")
    parser.add_argument("--entity-id", type=int)
    parser.add_argument("--limit", type=int, default=100)
