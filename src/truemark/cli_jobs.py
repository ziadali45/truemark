"""Calibration job CLI commands.

Jobs are opened against an instrument, optionally assigned a
technician and a reference standard, moved through their lifecycle
and batched for bulk operations. A quarantined standard is refused
at creation and assignment by the domain, not by this layer.
"""

import argparse

from truemark import capacity, decision_detail, guard_band_advice, guard_band_report
from truemark import cli_common as cc
from truemark.dates import optional_date
from truemark.decisions import parse_decision_rule
from truemark.errors import ValidationError
from truemark.guard_band_advice import parse_alpha_choice
from truemark.job_batch_run import batch_summary, list_items, run_batch
from truemark.job_batches import create_batch, get_batch, list_batches
from truemark.jobs import apply_procedure, assign_job, create_job, get_job, list_jobs
from truemark.jobs_lifecycle import set_decision_rule, transition_job
from truemark.money import parse_cents
from truemark.specs import JobStatus
from truemark.store import Store
from truemark.validation import parse_enum, parse_positive_decimal


def parse_status(value: str) -> JobStatus:
    return parse_enum("status", JobStatus, value)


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
        decision_rule=parse_decision_rule(args.decision_rule or "guard_band"),
    )


def _guard_bands(store: Store, args: argparse.Namespace) -> list[guard_band_report.GuardBandRow]:
    factor = parse_positive_decimal("coverage-factor", args.coverage_factor or "2")
    return guard_band_report.job_guard_band_rows(
        store, args.id, alphas=parse_alpha_choice(args.alpha), coverage_factor=factor
    )


def _guard_band_summary(
    store: Store, args: argparse.Namespace
) -> list[guard_band_report.GuardBandSummary]:
    factor = parse_positive_decimal("coverage-factor", args.coverage_factor or "2")
    return guard_band_report.job_guard_band_summary(
        store, args.id, alphas=parse_alpha_choice(args.alpha), coverage_factor=factor
    )


def _guard_band_headroom(
    store: Store, args: argparse.Namespace
) -> list[guard_band_advice.HeadroomRow]:
    factor = parse_positive_decimal("coverage-factor", args.coverage_factor or "2")
    return guard_band_advice.job_guard_band_headroom(
        store, args.id, alphas=parse_alpha_choice(args.alpha), coverage_factor=factor
    )


def _guard_band_advice(store: Store, args: argparse.Namespace) -> object:
    factor = parse_positive_decimal("coverage-factor", args.coverage_factor or "2")
    return guard_band_advice.job_guard_band_advice(store, args.id, coverage_factor=factor)


def _add_guard_args(parser: argparse.ArgumentParser, *, alpha: bool = True) -> None:
    """The shared --alpha/--coverage-factor flags of guard-band leaves."""
    if alpha:
        parser.add_argument("--alpha", help="one alpha level, e.g. 0.05 or 5% (default: all)")
    parser.add_argument("--coverage-factor", help="k behind expanded uncertainty (default 2)")


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    jobs = cc.add_group(subparsers, "job", "calibration jobs")
    cc.add_leaf(
        jobs,
        "create",
        "open a calibration job",
        cc.fields_handler(_create),
        actor=True,
        required_ids=("--instrument",),
        ids=("--technician", "--standard"),
        flags=("--code", "--received-on"),
        optional_flags=("--promised-on", "--price", "--notes", "--decision-rule"),
    )
    listing = cc.table_handler(
        lambda store, args: list_jobs(
            store,
            status=parse_status(args.status) if args.status else None,
            instrument_id=args.instrument,
            **cc.page_kwargs(args),
        ),
        cc.cols("id code instrument_id status received_on promised_on"),
    )
    cc.add_list_leaf(jobs, "list calibration jobs", listing, status=True, ids=("--instrument",))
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
    parser.add_argument("--technician", type=int, help="technician id to assign")
    parser.add_argument("--standard", type=int, help="reference standard id to assign")
    suggest = cc.table_handler(
        lambda store, args: capacity.suggest_assignment(store, args.id, week_of=args.week_of),
        cc.cols("technician_code headroom_minutes fits competent"),
    )
    cc.add_id_leaf(
        jobs, "suggest-assignment", "rank technicians for a job", suggest, flags=("--week-of",)
    )
    margins = cc.table_handler(
        lambda store, args: decision_detail.job_margins(store, args.id),
        cc.cols("label phase decision measured error margin margin_pct tur risk"),
    )
    cc.add_id_leaf(jobs, "margins", "per-point decision margins", margins)
    risk = cc.fields_handler(lambda store, args: decision_detail.job_risk_summary(store, args.id))
    cc.add_id_leaf(jobs, "risk", "decision risk summary", risk)
    guard_cols = "label phase alpha decision measured guard_width acceptance_low"
    guard = cc.table_handler(_guard_bands, cc.cols(guard_cols + " acceptance_high"))
    parser = cc.add_id_leaf(jobs, "guard-bands", "decisions per guard-band alpha", guard)
    _add_guard_args(parser)
    summary_cols = "alpha z_value points passed indeterminate failed overall"
    guard_summary = cc.table_handler(_guard_band_summary, cc.cols(summary_cols))
    parser = cc.add_id_leaf(jobs, "guard-band-summary", "overall per alpha level", guard_summary)
    _add_guard_args(parser)
    headroom_cols = "label phase alpha decision uncertainty max_uncertainty headroom action"
    headroom = cc.table_handler(_guard_band_headroom, cc.cols(headroom_cols))
    parser = cc.add_id_leaf(jobs, "guard-band-headroom", "uncertainty headroom per alpha", headroom)
    _add_guard_args(parser)
    advice = cc.fields_handler(_guard_band_advice)
    parser = cc.add_id_leaf(jobs, "guard-band-advice", "strictest passing alpha", advice)
    _add_guard_args(parser, alpha=False)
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
    cc.add_id_arg(parser, "--procedure", required=True)
    rule = cc.fields_handler(
        lambda store, args: set_decision_rule(
            store, actor=args.actor, job_id=args.id, rule=parse_decision_rule(args.rule)
        )
    )
    cc.add_id_leaf(
        jobs, "decision-rule", "set the job decision rule", rule, actor=True, flags=("--rule",)
    )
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
        optional_flags=("--target-status", "--promised-on"),
        note=True,
    )
    parser.add_argument("--technician", type=int, help="technician id for assign batches")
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
