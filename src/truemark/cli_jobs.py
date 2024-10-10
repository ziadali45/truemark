"""Calibration job CLI commands."""

import argparse

from truemark.cli_common import add_group, add_leaf
from truemark.dates import optional_date
from truemark.errors import ValidationError
from truemark.jobs import assign_job, create_job, get_job, list_jobs, transition_job
from truemark.money import parse_cents
from truemark.render import render_fields, render_table
from truemark.specs import JobStatus
from truemark.store import Store


def parse_status(value: str) -> JobStatus:
    try:
        return JobStatus(value.strip().lower())
    except ValueError:
        names = ", ".join(status.value for status in JobStatus)
        raise ValidationError(f"status must be one of: {names}; got {value!r}") from None


def _create(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    job = create_job(
        store,
        actor=args.actor,
        code=args.code,
        instrument_id=args.instrument,
        received_on=args.received_on,
        technician_id=args.technician,
        standard_id=args.standard,
        promised_on=args.promised_on,
        price_cents=parse_cents("price", args.price) if args.price else 0,
        notes=args.notes,
    )
    return job, render_fields(job)


def _list(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    jobs = list_jobs(
        store,
        status=parse_status(args.status) if args.status else None,
        instrument_id=args.instrument,
    )
    return jobs, render_table(
        jobs, ["id", "code", "instrument_id", "status", "received_on", "promised_on"]
    )


def _show(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    job = get_job(store, args.id)
    return job, render_fields(job)


def _assign(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    job = assign_job(
        store,
        actor=args.actor,
        job_id=args.id,
        technician_id=args.technician,
        standard_id=args.standard,
    )
    return job, render_fields(job)


def _transition(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    job = transition_job(
        store,
        actor=args.actor,
        job_id=args.id,
        target=parse_status(args.target),
        on=optional_date("on", args.on),
    )
    return job, render_fields(job)


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    jobs = add_group(subparsers, "job", "calibration jobs")
    parser = add_leaf(jobs, "create", "open a calibration job", _create, actor=True)
    parser.add_argument("--code", required=True)
    parser.add_argument("--instrument", type=int, required=True)
    parser.add_argument("--received-on", required=True, help="YYYY-MM-DD")
    parser.add_argument("--technician", type=int)
    parser.add_argument("--standard", type=int)
    parser.add_argument("--promised-on", help="YYYY-MM-DD")
    parser.add_argument("--price", help="USD amount, e.g. 150.00")
    parser.add_argument("--notes")
    parser = add_leaf(jobs, "list", "list calibration jobs", _list)
    parser.add_argument("--status")
    parser.add_argument("--instrument", type=int)
    parser = add_leaf(jobs, "show", "show one job", _show)
    parser.add_argument("id", type=int)
    parser = add_leaf(jobs, "assign", "assign technician/standard", _assign, actor=True)
    parser.add_argument("id", type=int)
    parser.add_argument("--technician", type=int)
    parser.add_argument("--standard", type=int)
    parser = add_leaf(jobs, "transition", "move a job to a new status", _transition, actor=True)
    parser.add_argument("id", type=int)
    parser.add_argument("--to", dest="target", required=True)
    parser.add_argument("--on", help="completion date YYYY-MM-DD")
