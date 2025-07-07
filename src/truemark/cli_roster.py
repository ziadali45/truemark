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
    holiday = cc.fields_handler(
        lambda store, args: record_holiday(
            store, actor=args.actor, holiday_on=args.on, name=args.name
        )
    )
    cc.add_leaf(
        group,
        "holiday",
        "record a lab holiday",
        holiday,
        actor=True,
        on=True,
        flags=("--name",),
    )
    holidays = cc.table_handler(
        lambda store, args: list_holidays(store, year=args.year, **cc.page_kwargs(args)),
        cc.cols("id holiday_on name recorded_by"),
    )
    parser = cc.add_leaf(group, "holidays", "list lab holidays", holidays, paged=True)
    parser.add_argument("--year", type=int)
    leave = cc.fields_handler(
        lambda store, args: request_leave(
            store,
            actor=args.actor,
            code=args.code,
            technician_id=args.technician,
            kind=args.kind,
            starts_on=args.starts_on,
            ends_on=args.ends_on,
            note=args.note,
        )
    )
    cc.add_leaf(
        group,
        "leave-request",
        "request technician leave",
        leave,
        actor=True,
        flags=("--code", "--kind", "--starts-on", "--ends-on"),
        required_ids=("--technician",),
        note=True,
    )
    listing = cc.table_handler(
        lambda store, args: list_leave(
            store, technician_id=args.technician, status=args.status, **cc.page_kwargs(args)
        ),
        cc.cols("id code technician_id kind starts_on ends_on status requested_by decided_by"),
    )
    parser = cc.add_leaf(
        group, "leave-list", "list technician leave", listing, status=True, paged=True
    )
    parser.add_argument("--technician", type=int)
    decide = cc.fields_handler(
        lambda store, args: decide_leave(
            store, actor=args.actor, leave_id=args.id, decision=args.decision
        )
    )
    cc.add_id_leaf(
        group,
        "leave-decide",
        "approve, reject or cancel leave",
        decide,
        actor=True,
        flags=("--decision",),
    )
    check = cc.fields_handler(
        lambda store, args: availability(store, args.technician, on=cc.as_of_date(args))
    )
    cc.add_leaf(
        group,
        "availability",
        "one technician's availability",
        check,
        as_of=True,
        required_ids=("--technician",),
    )
    available = cc.table_handler(
        lambda store, args: available_technicians(store, on=cc.as_of_date(args)),
        cc.cols("technician_id technician_code on available reason"),
    )
    cc.add_leaf(group, "available", "technicians available on a day", available, as_of=True)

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
