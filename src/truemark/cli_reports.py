"""Scheduling, summary and audit CLI commands."""

import argparse
from datetime import date

from truemark.cli_common import add_leaf, fields_outcome, table_outcome
from truemark.dates import parse_date
from truemark.reports import lab_summary
from truemark.scheduling import due_instruments
from truemark.store import Store


def _due(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    as_of = parse_date("as_of", args.as_of) if args.as_of else date.today()
    items = due_instruments(store, as_of=as_of, within_days=args.within_days)
    return table_outcome(
        items,
        ["instrument_id", "code", "description", "next_due_on", "days_until_due", "overdue"],
    )


def _summary(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    as_of = parse_date("as_of", args.as_of) if args.as_of else date.today()
    return fields_outcome(lab_summary(store, as_of=as_of))


def _audit(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    entries = store.list_audit(
        entity_type=args.entity_type, entity_id=args.entity_id, limit=args.limit
    )
    return table_outcome(entries, ["id", "actor", "action", "entity_type", "entity_id", "detail"])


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
