"""Calibration job CLI commands."""

import argparse

from truemark import capacity, decision_detail
from truemark import cli_common as cc
from truemark.dates import optional_date
from truemark.decisions import parse_decision_rule
from truemark.errors import ValidationError
from truemark.job_batch_run import batch_summary, list_items, run_batch
from truemark.job_batches import create_batch, get_batch, list_batches
from truemark.jobs import apply_procedure, assign_job, create_job, get_job, list_jobs
from truemark.jobs_lifecycle import set_decision_rule, transition_job
from truemark.money import parse_cents
from truemark.specs import JobStatus
from truemark.store import Store


def parse_status(value: str) -> JobStatus:
    try:
        return JobStatus(value.strip().lower())
    except ValueError:
        names = ", ".join(status.value for status in JobStatus)
        raise ValidationError(f"status must be one of: {names}; got {value!r}") from None


def _create(store: Store, args: argparse.Namespace) -> object:
    return create_job(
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
        decision_rule=parse_decision_rule(args.decision_rule),
    )


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    jobs = cc.add_group(subparsers, "job", "calibration jobs")
    parser = cc.add_leaf(
        jobs, "create", "open a calibration job", cc.fields_handler(_create), actor=True
    )
    parser.add_argument("--code", required=True)
    parser.add_argument("--instrument", type=int, required=True)
    parser.add_argument("--received-on", required=True, help="YYYY-MM-DD")
    parser.add_argument("--technician", type=int)
    parser.add_argument("--standard", type=int)
    parser.add_argument("--promised-on", help="YYYY-MM-DD")
    parser.add_argument("--price", help="USD amount, e.g. 150.00")
    parser.add_argument("--notes")
    parser.add_argument(
        "--decision-rule", default="guard_band", help="guard_band (default) or simple"
    )
    listing = cc.table_handler(
        lambda store, args: list_jobs(
            store,
            status=parse_status(args.status) if args.status else None,
            instrument_id=args.instrument,
            **cc.page_kwargs(args),
        ),
        ["id", "code", "instrument_id", "status", "received_on", "promised_on"],
    )
    parser = cc.add_list_leaf(jobs, "list calibration jobs", listing)
    parser.add_argument("--status")
    parser.add_argument("--instrument", type=int)
    cc.add_show_leaf(jobs, "show one job", get_job)
    assign = cc.fields_handler(
        lambda store, args: assign_job(
            store,
            actor=args.actor,
            job_id=args.id,
            technician_id=args.technician,
            standard_id=args.standard,
        )
    )
    parser = cc.add_id_leaf(jobs, "assign", "assign technician/standard", assign, actor=True)
    parser.add_argument("--technician", type=int)
    parser.add_argument("--standard", type=int)
    suggest = cc.table_handler(
        lambda store, args: capacity.suggest_assignment(store, args.id, week_of=args.week_of),
        ["technician_code", "headroom_minutes", "fits", "competent"],
    )
    parser = cc.add_id_leaf(jobs, "suggest-assignment", "rank technicians for a job", suggest)
    parser.add_argument("--week-of", required=True, help="any date in the target week")
    margins = cc.table_handler(
        lambda store, args: decision_detail.job_margins(store, args.id),
        cc.cols("label phase decision measured error margin margin_pct tur risk"),
    )
    cc.add_id_leaf(jobs, "margins", "per-point decision margins", margins)
    risk = cc.fields_handler(lambda store, args: decision_detail.job_risk_summary(store, args.id))
    cc.add_id_leaf(jobs, "risk", "decision risk summary", risk)
    transition = cc.fields_handler(
        lambda store, args: transition_job(
            store,
            actor=args.actor,
            job_id=args.id,
            target=parse_status(args.target),
            on=optional_date("on", args.on),
        )
    )
    parser = cc.add_id_leaf(
        jobs, "transition", "move a job to a new status", transition, actor=True
    )
    parser.add_argument("--to", dest="target", required=True)
    parser.add_argument("--on", help="completion date YYYY-MM-DD")
    apply = cc.fields_handler(
        lambda store, args: apply_procedure(
            store, actor=args.actor, job_id=args.id, procedure_id=args.procedure
        )
    )
    parser = cc.add_id_leaf(
        jobs, "apply-procedure", "apply a procedure template to this job", apply, actor=True
    )
    parser.add_argument("--procedure", type=int, required=True)
    rule = cc.fields_handler(
        lambda store, args: set_decision_rule(
            store, actor=args.actor, job_id=args.id, rule=parse_decision_rule(args.rule)
        )
    )
    parser = cc.add_id_leaf(jobs, "decision-rule", "set the job decision rule", rule, actor=True)
    parser.add_argument("--rule", required=True, help="guard_band or simple")
    _register_batches(jobs)


def _job_ids(raw: str) -> list[int]:
    try:
        return [int(part) for part in raw.split(",") if part.strip()]
    except ValueError:
        raise ValidationError(f"jobs must be comma-separated ids; got {raw!r}") from None


def _register_batches(jobs: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    def create(store: Store, args: argparse.Namespace) -> object:
        return create_batch(
            store,
            actor=args.actor,
            code=args.code,
            operation=args.operation,
            job_ids=_job_ids(args.jobs),
            created_on=args.on,
            target_status=args.target_status,
            technician_id=args.technician,
            promised_on=args.promised_on,
            note=args.note,
        )

    parser = cc.add_leaf(
        jobs,
        "batch-create",
        "create a batch job operation",
        cc.fields_handler(create),
        actor=True,
        on=True,
        flags=("--code", "--operation", "--jobs"),
        note=True,
    )
    parser.add_argument("--target-status")
    parser.add_argument("--technician", type=int)
    parser.add_argument("--promised-on")
    listing = cc.table_handler(
        lambda store, args: list_batches(store, status=args.status, **cc.page_kwargs(args)),
        cc.cols(
            "id code operation target_status technician_id promised_on status succeeded failed"
        ),
    )
    cc.add_leaf(jobs, "batch-list", "list job batches", listing, status=True, paged=True)
    cc.add_id_leaf(
        jobs,
        "batch-show",
        "show one job batch",
        cc.fields_handler(lambda store, args: get_batch(store, args.id)),
    )
    items = cc.table_handler(
        lambda store, args: list_items(store, args.id),
        cc.cols("id batch_id job_id position outcome error_code error_detail"),
    )
    cc.add_id_leaf(jobs, "batch-items", "per-job batch outcomes", items)
    run = cc.fields_handler(
        lambda store, args: run_batch(store, actor=args.actor, batch_id=args.id, run_on=args.on)
    )
    cc.add_id_leaf(jobs, "batch-run", "run a draft job batch", run, actor=True, on=True)
    summary = cc.fields_handler(lambda store, args: batch_summary(store, args.id))
    cc.add_id_leaf(jobs, "batch-summary", "batch outcome totals", summary)
