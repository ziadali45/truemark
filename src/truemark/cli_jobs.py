"""Calibration job CLI commands.

Jobs are opened against an instrument, optionally assigned a
technician and a reference standard, moved through their lifecycle
and batched for bulk operations. A quarantined standard is refused
at creation and assignment by the domain, not by this layer.
"""

import argparse
from decimal import Decimal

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


def _factor(args: argparse.Namespace) -> Decimal:
    return parse_positive_decimal("coverage-factor", args.coverage_factor or "2")


def _guard_bands(store: Store, args: argparse.Namespace) -> list[guard_band_report.GuardBandRow]:
    return guard_band_report.job_guard_band_rows(
        store, args.id, alphas=parse_alpha_choice(args.alpha), coverage_factor=_factor(args)
    )


def _guard_band_summary(
    store: Store, args: argparse.Namespace
) -> list[guard_band_report.GuardBandSummary]:
    return guard_band_report.job_guard_band_summary(
        store, args.id, alphas=parse_alpha_choice(args.alpha), coverage_factor=_factor(args)
    )


def _guard_band_headroom(
    store: Store, args: argparse.Namespace
) -> list[guard_band_advice.HeadroomRow]:
    return guard_band_advice.job_guard_band_headroom(
        store, args.id, alphas=parse_alpha_choice(args.alpha), coverage_factor=_factor(args)
    )


def _guard_band_advice(store: Store, args: argparse.Namespace) -> object:
    return guard_band_advice.job_guard_band_advice(store, args.id, coverage_factor=_factor(args))


def _add_guard_args(parser: argparse.ArgumentParser, *, alpha: bool = True) -> None:
    """The shared --alpha/--coverage-factor flags of guard-band leaves."""
    if alpha:
        parser.add_argument("--alpha", help="one alpha level, e.g. 0.05 or 5% (default: all)")
    parser.add_argument("--coverage-factor", help="k behind expanded uncertainty (default 2)")


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    jobs = cc.add_group(subparsers, "job", "calibration jobs")
    tables = cc.register_tables(
        jobs,
        [
            cc.table(
                "list",
                "list calibration jobs",
                lambda store, args: list_jobs(
                    store,
                    status=parse_status(args.status) if args.status else None,
                    instrument_id=args.instrument,
                    **cc.page_kwargs(args),
                ),
                "id code instrument_id status received_on promised_on",
                status=True,
                paged=True,
                ids=("--instrument",),
            ),
            cc.table(
                "suggest-assignment",
                "rank technicians for a job",
                lambda store, args: capacity.suggest_assignment(
                    store, args.id, week_of=args.week_of
                ),
                "technician_code headroom_minutes fits competent",
                id_scoped=True,
                flags=("--week-of",),
            ),
            cc.table(
                "margins",
                "per-point decision margins",
                lambda store, args: decision_detail.job_margins(store, args.id),
                "label phase decision measured error margin margin_pct tur risk",
                id_scoped=True,
            ),
            cc.table(
                "guard-bands",
                "decisions per guard-band alpha",
                _guard_bands,
                "label phase alpha decision measured guard_width acceptance_low acceptance_high",
                id_scoped=True,
            ),
            cc.table(
                "guard-band-summary",
                "overall per alpha level",
                _guard_band_summary,
                "alpha z_value points passed indeterminate failed overall",
                id_scoped=True,
            ),
            cc.table(
                "guard-band-headroom",
                "uncertainty headroom per alpha",
                _guard_band_headroom,
                "label phase alpha decision uncertainty max_uncertainty headroom action",
                id_scoped=True,
            ),
        ],
    )
    for verb in ("guard-bands", "guard-band-summary", "guard-band-headroom"):
        _add_guard_args(tables[verb])
    leaves = cc.register_leaves(
        jobs,
        [
            cc.leaf(
                "create",
                "open a calibration job",
                _create,
                actor=True,
                required_ids=("--instrument",),
                ids=("--technician", "--standard"),
                flags=("--code", "--received-on"),
                optional_flags=("--promised-on", "--price", "--notes", "--decision-rule"),
            ),
            cc.leaf(
                "show", "show one job", lambda store, args: get_job(store, args.id), id_scoped=True
            ),
            cc.leaf(
                "assign",
                "assign technician/standard",
                cc.producer(
                    assign_job, "actor job_id:id technician_id:technician standard_id:standard"
                ),
                actor=True,
                id_scoped=True,
            ),
            cc.leaf(
                "risk",
                "decision risk summary",
                lambda store, args: decision_detail.job_risk_summary(store, args.id),
                id_scoped=True,
            ),
            cc.leaf(
                "guard-band-advice",
                "strictest passing alpha",
                _guard_band_advice,
                id_scoped=True,
            ),
            cc.leaf(
                "transition",
                "move a job to a new status",
                lambda store, args: transition_job(
                    store,
                    actor=args.actor,
                    job_id=args.id,
                    target=parse_status(args.target),
                    on=optional_date("on", args.on),
                ),
                actor=True,
                id_scoped=True,
            ),
            cc.leaf(
                "apply-procedure",
                "apply a procedure template to this job",
                cc.producer(apply_procedure, "actor job_id:id procedure_id:procedure"),
                actor=True,
                id_scoped=True,
                required_ids=("--procedure",),
            ),
            cc.leaf(
                "decision-rule",
                "set the job decision rule",
                lambda store, args: set_decision_rule(
                    store, actor=args.actor, job_id=args.id, rule=parse_decision_rule(args.rule)
                ),
                actor=True,
                id_scoped=True,
                flags=("--rule",),
            ),
        ],
    )
    leaves["assign"].add_argument("--technician", type=int, help="technician id to assign")
    leaves["assign"].add_argument("--standard", type=int, help="reference standard id to assign")
    _add_guard_args(leaves["guard-band-advice"], alpha=False)
    leaves["transition"].add_argument("--to", dest="target", required=True)
    leaves["transition"].add_argument("--on", help="completion date YYYY-MM-DD")
    _register_batches(jobs)


def _job_ids(raw: str) -> list[int]:
    try:
        return [int(part) for part in raw.split(",") if part.strip()]
    except ValueError:
        raise ValidationError(f"jobs must be comma-separated ids; got {raw!r}") from None


def _create_batch(store: Store, args: argparse.Namespace) -> object:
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


def _register_batches(jobs: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    cc.register_tables(
        jobs,
        [
            cc.table(
                "batch-list",
                "list job batches",
                lambda store, args: list_batches(store, status=args.status, **cc.page_kwargs(args)),
                "id code operation target_status technician_id promised_on status succeeded failed",
                status=True,
                paged=True,
            ),
            cc.table(
                "batch-items",
                "per-job batch outcomes",
                lambda store, args: list_items(store, args.id),
                "id batch_id job_id position outcome error_code error_detail",
                id_scoped=True,
            ),
        ],
    )
    leaves = cc.register_leaves(
        jobs,
        [
            cc.leaf(
                "batch-create",
                "create a batch job operation",
                _create_batch,
                actor=True,
                on=True,
                note=True,
                flags=("--code", "--operation", "--jobs"),
                optional_flags=("--target-status", "--promised-on"),
            ),
            cc.leaf(
                "batch-show",
                "show one job batch",
                lambda store, args: get_batch(store, args.id),
                id_scoped=True,
            ),
            cc.leaf(
                "batch-run",
                "run a draft job batch",
                cc.producer(run_batch, "actor batch_id:id run_on:on"),
                actor=True,
                on=True,
                id_scoped=True,
            ),
            cc.leaf(
                "batch-summary",
                "batch outcome totals",
                lambda store, args: batch_summary(store, args.id),
                id_scoped=True,
            ),
        ],
    )
    leaves["batch-create"].add_argument(
        "--technician", type=int, help="technician id for assign batches"
    )
