"""Environmental condition CLI commands."""

import argparse

from truemark import cli_common as cc
from truemark.dates import parse_date
from truemark.environment import latest_reading, list_readings, record_reading
from truemark.environment_limits import assess
from truemark.errors import NotFoundError
from truemark.procedures import get_procedure
from truemark.store import Store


def _latest(store: Store, args: argparse.Namespace) -> object:
    reading = latest_reading(store, location=args.location)
    if reading is None:
        raise NotFoundError("no environment reading recorded")
    return reading


def _check(store: Store, args: argparse.Namespace) -> dict[str, object]:
    procedure = get_procedure(store, args.procedure)
    assessment = assess(store, procedure, on=parse_date("on", args.on), location=args.location)
    return {
        "procedure_code": procedure.code,
        "env_policy": procedure.env_policy,
        "ok": assessment.ok,
        "violations": list(assessment.violations),
        "reading": assessment.reading,
    }


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    group = cc.add_group(subparsers, "environment", "environmental conditions")
    record = cc.fields_handler(
        lambda store, args: record_reading(
            store,
            actor=args.actor,
            location=args.location,
            temperature_c=args.temperature,
            humidity_pct=args.humidity,
            recorded_on=args.on,
            notes=args.notes,
        )
    )
    parser = cc.add_leaf(group, "record", "record a condition reading", record, actor=True)
    parser.add_argument("--location", required=True)
    parser.add_argument("--temperature", required=True, help="degrees Celsius")
    parser.add_argument("--humidity", required=True, help="relative humidity percent")
    parser.add_argument("--on", required=True, help="recorded date YYYY-MM-DD")
    parser.add_argument("--notes")
    listing = cc.table_handler(
        lambda store, args: list_readings(store, location=args.location, limit=args.limit),
        ["id", "location", "temperature_c", "humidity_pct", "recorded_on", "recorded_by"],
    )
    parser = cc.add_leaf(group, "list", "list condition readings", listing)
    parser.add_argument("--location")
    parser.add_argument("--limit", type=int, default=50)
    parser = cc.add_leaf(group, "latest", "show the latest reading", cc.fields_handler(_latest))
    parser.add_argument("--location")
    parser = cc.add_leaf(
        group, "check", "check conditions against a procedure", cc.fields_handler(_check)
    )
    parser.add_argument("--procedure", type=int, required=True)
    parser.add_argument("--on", required=True, help="judge as of YYYY-MM-DD")
    parser.add_argument("--location")
