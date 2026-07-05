"""Environmental condition CLI commands.

Readings are recorded per location; ``check`` judges the latest
reading against one procedure's stated limits without recording
anything new. Alarm rules and events share this group because they
consume the same readings (see cli_env_alarms).
"""

import argparse

from truemark import cli_common as cc
from truemark import cli_env_alarms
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
        cc.producer(
            record_reading,
            "actor location temperature_c:temperature humidity_pct:humidity recorded_on:on notes",
        )
    )
    cc.add_leaf(
        group,
        "record",
        "record a condition reading",
        record,
        actor=True,
        on=True,
        flags=("--location", "--temperature", "--humidity"),
        optional_flags=("--notes",),
    )
    listing = cc.table_handler(
        cc.producer(list_readings, "location limit"),
        cc.cols("id location temperature_c humidity_pct recorded_on recorded_by"),
    )
    parser = cc.add_leaf(
        group, "list", "list condition readings", listing, optional_flags=("--location",)
    )
    parser.add_argument("--limit", type=int, default=50)
    cc.add_leaf(
        group,
        "latest",
        "show the latest reading",
        cc.fields_handler(_latest),
        optional_flags=("--location",),
    )
    cc.add_leaf(
        group,
        "check",
        "check conditions against a procedure",
        cc.fields_handler(_check),
        on=True,
        procedure=True,
        optional_flags=("--location",),
    )
    cli_env_alarms.register(group)
