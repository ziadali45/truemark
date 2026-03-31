"""Technician competency CLI commands.

Competency records rate technicians per instrument type with an
expiry; the matrix, gaps and at-risk views show where cover is
thin or a job would outlive its technician's assessment.
"""

import argparse

from truemark import cli_common as cc
from truemark import (
    competencies,
    competencies_booking,
    competencies_forecast,
    competencies_report,
)


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    group = cc.add_group(subparsers, "competency", "technician competency records")

    spec = "actor technician_id:technician instrument_type level assessed_on expires_on assessor?"
    record = cc.producer(competencies.record_competency, spec)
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
    cliffs = cc.table_handler(
        lambda store, args: competencies_forecast.coverage_cliffs(store, as_of=cc.as_of_text(args)),
        cc.cols(
            "instrument_type competent_now drops_below_two_on drops_below_one_on next_expiry_on"
        ),
    )
    cc.add_leaf(group, "cliffs", "when coverage drops below two and one", cliffs, as_of=True)
    renewals = cc.table_handler(
        lambda store, args: competencies_forecast.renewals_due(
            store, as_of=cc.as_of_text(args), within_days=args.within_days or 90
        ),
        cc.cols("technician_code instrument_type level expires_on days_left sole_holder"),
    )
    parser = cc.add_leaf(
        group, "renewals", "renewals due, sole holders first", renewals, as_of=True
    )
    parser.add_argument("--within-days", type=int, help="horizon days, default 90")
    _register_bookings(group)


def _register_bookings(
    group: "argparse._SubParsersAction[argparse.ArgumentParser]",
) -> None:
    """Renewal bookings: book from forecast, complete, report gaps."""
    book = (
        "actor code technician_id:technician instrument_type session_on provider booked_on:on note?"
    )
    tables = cc.tables(
        group,
        cc.table(
            "renewal-bookings",
            "competency renewal bookings",
            lambda store, args: competencies_booking.list_bookings(
                store,
                status=args.status,
                technician_id=args.technician,
                **cc.page_kwargs(args),
            ),
            "id code technician_id instrument_type expires_on session_on provider status",
            status=True,
            paged=True,
            ids=("--technician",),
        ),
        cc.table(
            "renewal-coverage",
            "due renewals with booking or gap",
            lambda store, args: competencies_booking.renewal_coverage(
                store, as_of=cc.as_of_text(args), within_days=args.within_days or 90
            ),
            "technician_code instrument_type expires_on days_left"
            " sole_holder booking_code session_on",
            as_of=True,
        ),
        cc.table(
            "renewal-book-due",
            "book every renewal due in the window",
            lambda store, args: competencies_booking.book_renewals_due(
                store,
                actor=args.actor,
                as_of=cc.as_of_text(args),
                within_days=args.within_days or 90,
                session_on=args.session_on,
                provider=args.provider,
            ),
            "technician_code instrument_type booked detail",
            actor=True,
            as_of=True,
            flags=("--session-on", "--provider"),
        ),
    )
    leaves = cc.register_leaves(
        group,
        [
            cc.leaf(
                "renewal-book",
                "book one renewal session",
                cc.producer(competencies_booking.book_renewal, book),
                actor=True,
                on=True,
                note=True,
                required_ids=("--technician",),
                flags=("--code", "--instrument-type", "--session-on", "--provider"),
            ),
            cc.transition(
                "renewal-complete",
                "complete a booking, record assessment",
                cc.producer(
                    competencies_booking.complete_booking,
                    "actor booking_id:id on level# new_expires_on assessor?",
                ),
                flags=("--new-expires-on",),
                optional_flags=("--assessor",),
            ),
            cc.transition(
                "renewal-cancel",
                "cancel a renewal booking",
                cc.producer(competencies_booking.cancel_booking, "actor booking_id:id on"),
            ),
            cc.transition(
                "renewal-no-show",
                "mark a booking session missed",
                cc.producer(competencies_booking.mark_no_show, "actor booking_id:id on"),
            ),
            cc.leaf(
                "renewal-summary",
                "renewal booking totals",
                lambda store, args: competencies_booking.booking_summary(
                    store, as_of=cc.as_of_text(args)
                ),
                as_of=True,
            ),
        ],
    )
    leaves["renewal-complete"].add_argument("--level", type=int, required=True)
    for verb in ("renewal-coverage", "renewal-book-due"):
        tables[verb].add_argument("--within-days", type=int, help="horizon days, default 90")
