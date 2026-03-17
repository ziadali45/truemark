"""Roster CLI: holidays, leave and availability."""

import argparse

from truemark import cli_common as cc
from truemark.dates import parse_date
from truemark.roster import list_holidays, record_holiday, request_leave
from truemark.roster_availability import (
    availability,
    available_minutes,
    available_technicians,
    decide_leave,
    list_leave,
)
from truemark.store import Store


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    group = cc.add_group(subparsers, "roster", "holidays, leave and availability")
    cc.add_leaf(
        group,
        "holiday",
        "record a lab holiday",
        cc.fields_handler(cc.producer(record_holiday, "actor holiday_on:on name")),
        actor=True,
        on=True,
        flags=("--name",),
    )
    holidays = cc.add_leaf(
        group,
        "holidays",
        "list lab holidays",
        cc.table_handler(
            lambda store, args: list_holidays(store, year=args.year, **cc.page_kwargs(args)),
            cc.cols("id holiday_on name recorded_by"),
        ),
        paged=True,
    )
    holidays.add_argument("--year", type=int)
    cc.add_leaf(
        group,
        "leave-request",
        "request technician leave",
        cc.fields_handler(
            cc.producer(
                request_leave,
                "actor code technician_id:technician kind starts_on ends_on note",
            )
        ),
        actor=True,
        flags=("--code", "--kind", "--starts-on", "--ends-on"),
        required_ids=("--technician",),
        note=True,
    )
    leave = cc.add_leaf(
        group,
        "leave-list",
        "list technician leave",
        cc.table_handler(
            lambda store, args: list_leave(
                store, technician_id=args.technician, status=args.status, **cc.page_kwargs(args)
            ),
            cc.cols("id code technician_id kind starts_on ends_on status requested_by decided_by"),
        ),
        status=True,
        paged=True,
    )
    leave.add_argument("--technician", type=int)
    cc.add_id_leaf(
        group,
        "leave-decide",
        "approve, reject or cancel leave",
        cc.fields_handler(cc.producer(decide_leave, "actor leave_id:id decision")),
        actor=True,
        flags=("--decision",),
    )
    cc.add_leaf(
        group,
        "availability",
        "one technician's availability",
        cc.fields_handler(
            lambda store, args: availability(store, args.technician, on=cc.as_of_date(args))
        ),
        as_of=True,
        required_ids=("--technician",),
    )
    cc.add_table_leaf(
        group,
        "available",
        "technicians available on a day",
        lambda store, args: available_technicians(store, on=cc.as_of_date(args)),
        cc.cols("technician_id technician_code on available reason"),
        as_of=True,
    )

    def minutes(store: Store, args: argparse.Namespace) -> object:
        return {
            "technician_id": args.technician,
            "available_minutes": available_minutes(
                store,
                args.technician,
                starts_on=parse_date("starts_on", args.starts_on),
                ends_on=parse_date("ends_on", args.ends_on),
            ),
        }

    cc.add_leaf(
        group,
        "minutes",
        "available minutes in a range",
        cc.fields_handler(minutes),
        flags=("--starts-on", "--ends-on"),
        required_ids=("--technician",),
    )
