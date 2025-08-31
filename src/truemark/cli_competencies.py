"""Technician competency CLI commands.

Competency records rate technicians per instrument type with an
expiry; the matrix, gaps and at-risk views show where cover is
thin or a job would outlive its technician's assessment.
"""

import argparse

from truemark import cli_common as cc
from truemark import competencies, competencies_report
from truemark.store import Store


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
        group,
        "record",
        "record an assessment",
        cc.fields_handler(record),
        actor=True,
        required_ids=("--technician",),
        flags=("--instrument-type", "--assessed-on", "--expires-on"),
        optional_flags=("--assessor",),
    )
    parser.add_argument("--level", type=int, required=True, help="1 junior to 5 lead")
    listing = cc.table_handler(
        lambda store, args: competencies.list_competencies(
            store, technician_id=args.technician, instrument_type=args.instrument_type
        ),
        cc.cols("id technician_id instrument_type level assessed_on expires_on"),
    )
    cc.add_leaf(
        group,
        "list",
        "list competency records",
        listing,
        ids=("--technician",),
        optional_flags=("--instrument-type",),
    )
    expiring = cc.table_handler(
        lambda store, args: competencies_report.expiring_competencies(
            store, as_of=cc.as_of_text(args), within_days=args.within_days or 90
        ),
        cc.cols("technician_code instrument_type level expires_on days_left"),
    )
    parser = cc.add_leaf(group, "expiring", "competencies expiring soon", expiring, as_of=True)
    parser.add_argument("--within-days", type=int, help="horizon days, default 90")
    matrix = cc.table_handler(
        lambda store, args: competencies_report.competency_matrix(store, as_of=cc.as_of_text(args)),
        cc.cols("technician_code instrument_type level expires_on"),
    )
    cc.add_leaf(group, "matrix", "technician by instrument type matrix", matrix, as_of=True)
    gaps = cc.table_handler(
        lambda store, args: competencies_report.coverage_gaps(store, as_of=cc.as_of_text(args)),
        cc.cols("instrument_type competent_technicians risk"),
    )
    cc.add_leaf(group, "gaps", "types with thin competency cover", gaps, as_of=True)
    at_risk = cc.table_handler(
        lambda store, args: competencies_report.jobs_at_risk(store, as_of=cc.as_of_text(args)),
        cc.cols("job_code technician_code instrument_type competency_expires_on promised_on"),
    )
    cc.add_leaf(group, "at-risk", "jobs outliving technician competency", at_risk, as_of=True)
