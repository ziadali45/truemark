"""Custody and shipping CLI commands (under ``instrument``)."""

import argparse

from truemark import cli_common as cc
from truemark import custody, custody_dispatch, shipping
from truemark.errors import NotFoundError
from truemark.store import Store


def _check_in(store: Store, args: argparse.Namespace) -> object:
    return custody.check_in(
        store,
        actor=args.actor,
        instrument_id=args.id,
        occurred_on=args.on,
        condition=args.condition,
        location=args.location,
        job_id=args.job,
        expected_return_on=args.expected_return,
        notes=args.notes or "",
    )


def _check_out(store: Store, args: argparse.Namespace) -> object:
    return custody_dispatch.check_out(
        store,
        actor=args.actor,
        instrument_id=args.id,
        occurred_on=args.on,
        condition=args.condition,
        location=args.location,
        notes=args.notes or "",
    )


def _transfer(store: Store, args: argparse.Namespace) -> object:
    return custody_dispatch.transfer(
        store,
        actor=args.actor,
        instrument_id=args.id,
        occurred_on=args.on,
        location=args.location,
        notes=args.notes or "",
    )


def _current(store: Store, args: argparse.Namespace) -> object:
    event = custody.current_custody(store, args.id)
    if event is None:
        raise NotFoundError(f"instrument {args.id} has no custody events")
    return event


def _labels(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    labels = shipping.ready_to_ship(store, as_of=args.as_of)
    if args.csv:
        return labels, shipping.labels_csv(labels).rstrip("\n")
    return cc.table_outcome(
        labels, ["customer_code", "instrument_code", "serial", "job_code", "address"]
    )


def register(instruments: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    parser = cc.add_id_leaf(
        instruments, "check-in", "receive an instrument", cc.fields_handler(_check_in), actor=True
    )
    parser.add_argument("--on", required=True, help="YYYY-MM-DD")
    parser.add_argument("--condition", default="good", help="good, worn, or damaged")
    parser.add_argument("--location", default="lab")
    parser.add_argument("--job", type=int)
    parser.add_argument("--expected-return", help="promised return date YYYY-MM-DD")
    parser.add_argument("--notes")
    parser = cc.add_id_leaf(
        instruments,
        "check-out",
        "dispatch an instrument",
        cc.fields_handler(_check_out),
        actor=True,
    )
    parser.add_argument("--on", required=True, help="YYYY-MM-DD")
    parser.add_argument("--condition", default="good", help="good, worn, or damaged")
    parser.add_argument("--location", default="customer")
    parser.add_argument("--notes")
    parser = cc.add_id_leaf(
        instruments, "transfer", "move an instrument", cc.fields_handler(_transfer), actor=True
    )
    parser.add_argument("--on", required=True, help="YYYY-MM-DD")
    parser.add_argument("--location", required=True)
    parser.add_argument("--notes")
    cc.add_id_leaf(instruments, "custody", "current custody state", cc.fields_handler(_current))
    history = cc.table_handler(
        lambda store, args: custody.custody_history(store, args.id, limit=args.limit),
        ["occurred_on", "event_type", "location", "condition", "handled_by", "notes"],
    )
    parser = cc.add_id_leaf(instruments, "history", "custody event history", history)
    parser.add_argument("--limit", type=int, default=100)
    overdue = cc.table_handler(
        lambda store, args: custody_dispatch.overdue_returns(store, as_of=args.as_of),
        ["instrument_code", "customer_code", "location", "expected_return_on", "days_overdue"],
    )
    parser = cc.add_leaf(instruments, "overdue", "instruments past promised return", overdue)
    parser.add_argument("--as-of", required=True, help="YYYY-MM-DD")
    label = cc.fields_handler(
        lambda store, args: shipping.label_for_instrument(store, args.id, job_id=args.job)
    )
    parser = cc.add_id_leaf(instruments, "label", "shipping label data", label)
    parser.add_argument("--job", type=int)
    parser = cc.add_leaf(instruments, "labels", "labels for completed jobs in custody", _labels)
    parser.add_argument("--as-of", required=True, help="YYYY-MM-DD")
    parser.add_argument("--csv", action="store_true", help="emit CSV instead of a table")
