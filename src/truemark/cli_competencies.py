"""Technician competency CLI commands."""

import argparse
from datetime import date

from truemark import cli_common as cc
from truemark import competencies, competencies_report
from truemark.store import Store


def _as_of(args: argparse.Namespace) -> str:
    return str(args.as_of or date.today().isoformat())


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    group = cc.add_group(subparsers, "competency", "technician competency records")

    def record(store: Store, args: argparse.Namespace) -> object:
        fields = {
            "actor": args.actor,
            "technician_id": args.technician,
            "instrument_type": args.instrument_type,
            "level": args.level,
            "assessed_on": args.assessed_on,
            "expires_on": args.expires_on,
            "assessor": args.assessor or "",
        }
        return competencies.record_competency(store, **fields)

    parser = cc.add_leaf(
        group, "record", "record an assessment", cc.fields_handler(record), actor=True
    )
    parser.add_argument("--technician", type=int, required=True)
    for flag in ("--instrument-type", "--assessed-on", "--expires-on"):
        parser.add_argument(flag, required=True)
    parser.add_argument("--level", type=int, required=True, help="1 junior to 5 lead")
    parser.add_argument("--assessor")
    listing = cc.table_handler(
        lambda store, args: competencies.list_competencies(
            store, technician_id=args.technician, instrument_type=args.instrument_type
        ),
        ["id", "technician_id", "instrument_type", "level", "assessed_on", "expires_on"],
    )
    parser = cc.add_leaf(group, "list", "list competency records", listing)
    parser.add_argument("--technician", type=int)
    parser.add_argument("--instrument-type")
    expiring = cc.table_handler(
        lambda store, args: competencies_report.expiring_competencies(
            store, as_of=_as_of(args), within_days=args.within_days
        ),
        ["technician_code", "instrument_type", "level", "expires_on", "days_left"],
    )
    parser = cc.add_leaf(group, "expiring", "competencies expiring soon", expiring)
    parser.add_argument("--as-of")
    parser.add_argument("--within-days", type=int, default=90)
    matrix = cc.table_handler(
        lambda store, args: competencies_report.competency_matrix(store, as_of=_as_of(args)),
        ["technician_code", "instrument_type", "level", "expires_on"],
    )
    parser = cc.add_leaf(group, "matrix", "technician by instrument type matrix", matrix)
    parser.add_argument("--as-of")
    gaps = cc.table_handler(
        lambda store, args: competencies_report.coverage_gaps(store, as_of=_as_of(args)),
        ["instrument_type", "competent_technicians", "risk"],
    )
    parser = cc.add_leaf(group, "gaps", "types with thin competency cover", gaps)
    parser.add_argument("--as-of")
    at_risk = cc.table_handler(
        lambda store, args: competencies_report.jobs_at_risk(store, as_of=_as_of(args)),
        ["job_code", "technician_code", "instrument_type", "competency_expires_on", "promised_on"],
    )
    parser = cc.add_leaf(group, "at-risk", "jobs outliving technician competency", at_risk)
    parser.add_argument("--as-of")
