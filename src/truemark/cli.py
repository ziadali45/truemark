"""Thin CLI: parse arguments, call the domain, format the result.

Exit codes: 0 answered, 1 negative/partial answer, 2 unusable input or
environment. Domain errors carry their own exit code and stable error code;
both are printed (JSON when ``--json`` is given, text on stderr otherwise)
so scripts never parse prose. Every reported failure — typed or
unexpected — is also recorded in the database error log
(``error list``/``show``/``summary``); unexpected exceptions surface
as ``unhandled_error`` with their traceback in the structured log.
When ``TRUEMARK_SENTRY_DSN`` is set, unhandled exceptions are also
captured to Sentry (see ``error_tracking``); typed refusals are not.
"""

import argparse
import logging
import os
import sys
import time
from collections.abc import Callable, Sequence
from pathlib import Path

from structlog.typing import FilteringBoundLogger

from truemark import (
    __version__,
    cli_accreditation,
    cli_activity,
    cli_actors,
    cli_assets,
    cli_audit,
    cli_authorizations,
    cli_backup,
    cli_billing,
    cli_branches,
    cli_budget_templates,
    cli_capacity,
    cli_capa,
    cli_certificates,
    cli_certifications,
    cli_checklists,
    cli_checks,
    cli_competencies,
    cli_complaints,
    cli_consumables,
    cli_contracts,
    cli_currency,
    cli_customers,
    cli_data_quality,
    cli_data_review,
    cli_documents,
    cli_entry_rules,
    cli_environment,
    cli_errors,
    cli_feedback,
    cli_forecast,
    cli_instruments,
    cli_intercomparisons,
    cli_intervals,
    cli_jobs,
    cli_loans,
    cli_measurements,
    cli_method_validation,
    cli_metrics,
    cli_nonconformances,
    cli_notifications,
    cli_objectives,
    cli_onboarding,
    cli_oot,
    cli_payment_plans,
    cli_portal,
    cli_pricing,
    cli_procedures,
    cli_proficiency,
    cli_quotations,
    cli_readiness,
    cli_reports,
    cli_retention,
    cli_review,
    cli_risks,
    cli_roster,
    cli_shifts,
    cli_sla,
    cli_snapshots,
    cli_standard_orders,
    cli_standards,
    cli_subcontract,
    cli_tax,
    cli_training_plans,
    cli_transfer,
)
from truemark.cli_common import Handler, RawHandler, add_leaf, fields_outcome
from truemark.error_events import record_error, record_unhandled, unhandled_message
from truemark.error_tracking import (
    capture_unhandled,
    flush_error_tracking,
    init_error_tracking,
)
from truemark.errors import InternalError, PartialError, TruemarkError
from truemark.health import check_health
from truemark.logsetup import configure as configure_logging
from truemark.logsetup import log_event
from truemark.metrics import record_command
from truemark.render import render_json
from truemark.store import Store

_GROUPS = (  # command groups in registration order; each owns its leaves
    cli_actors,
    cli_customers,
    cli_currency,
    cli_standards,
    cli_standard_orders,
    cli_tax,
    cli_instruments,
    cli_jobs,
    cli_measurements,
    cli_nonconformances,
    cli_certificates,
    cli_procedures,
    cli_quotations,
    cli_contracts,
    cli_competencies,
    cli_billing,
    cli_environment,
    cli_feedback,
    cli_transfer,
    cli_backup,
    cli_branches,
    cli_proficiency,
    cli_activity,
    cli_audit,
    cli_capa,
    cli_certifications,
    cli_authorizations,
    cli_documents,
    cli_notifications,
    cli_oot,
    cli_checks,
    cli_portal,
    cli_retention,
    cli_review,
    cli_risks,
    cli_reports,
    cli_sla,
    cli_snapshots,
    cli_subcontract,
    cli_metrics,
    cli_intervals,
    cli_loans,
    cli_assets,
    cli_accreditation,
    cli_complaints,
    cli_forecast,
    cli_roster,
    cli_pricing,
    cli_budget_templates,
    cli_data_review,
    cli_consumables,
    cli_errors,
    cli_checklists,
    cli_entry_rules,
    cli_shifts,
    cli_objectives,
    cli_method_validation,
    cli_intercomparisons,
    cli_readiness,
    cli_onboarding,
    cli_payment_plans,
    cli_training_plans,
    cli_data_quality,
    cli_capacity,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="truemark", description="Calibration laboratory operations"
    )
    parser.add_argument(
        "--db",
        default=os.environ.get("TRUEMARK_DB", "truemark.db"),
        help="database file (default truemark.db or TRUEMARK_DB)",
    )
    parser.add_argument("--log-level", help="DEBUG, INFO, WARNING, ERROR or CRITICAL")
    parser.add_argument("--log-file", help="write structured logs to this file")
    parser.add_argument("--version", action="version", version=f"truemark {__version__}")
    subparsers = parser.add_subparsers(dest="command", required=True)
    add_leaf(subparsers, "init", "create the database", _cmd_init)
    add_leaf(subparsers, "health", "database health checks", _cmd_health)
    for group in _GROUPS:
        group.register(subparsers)
    return parser


def _cmd_init(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    payload = {"database": str(store.path), "schema_version": store.schema_version()}
    return payload, f"database ready: {store.path} (schema {store.schema_version()})"


def _cmd_health(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    report = check_health(store)
    payload, text = fields_outcome(report)
    if not report.ok:
        raise PartialError(
            "database health problems: " + "; ".join(report.problems),
            payload=payload,
            text=text,
        )
    return payload, text


def _command_label(args: argparse.Namespace) -> str:
    parts = [str(args.command)]
    for key, value in vars(args).items():
        if key.endswith("_command") and value:
            parts.append(str(value))
    return " ".join(parts)


def _finish(
    logger: FilteringBoundLogger,
    label: str,
    started: float,
    *,
    ok: bool,
    message: str,
    error_code: str | None = None,
) -> None:
    """Log and count one finished command; the single exit-path recorder."""
    duration_ms = round((time.monotonic() - started) * 1000)
    record_command(label, duration_ms=duration_ms, ok=ok)
    fields: dict[str, object] = {"command": label, "duration_ms": duration_ms}
    if error_code is not None:
        fields["error"] = error_code
    log_event(logger, logging.INFO if ok else logging.WARNING, message, **fields)


def _with_recording_store(args: argparse.Namespace, record: Callable[[Store], object]) -> None:
    """Run one error-log write, best effort, against the command's db.

    Recording must never mask the original error: a missing or
    unreadable database simply leaves the failure unrecorded (it is
    still printed and counted).
    """
    if args.db == ":memory:" or not Path(args.db).exists():
        return
    try:
        with Store.open(args.db) as store:
            record(store)
    except (TruemarkError, OSError):
        return


def _actor_named(args: argparse.Namespace) -> str:
    """The actor as named on the command line, registered or not."""
    return str(getattr(args, "actor", "") or "")


def _record_failure(args: argparse.Namespace, label: str, error: TruemarkError) -> None:
    """Persist a typed failure in the error log, best effort."""

    def record(store: Store) -> object:
        return record_error(
            store,
            code=error.code,
            command=label,
            message=error.message,
            actor=_actor_named(args),
            exit_code=error.exit_code,
        )

    _with_recording_store(args, record)


def _record_unhandled(args: argparse.Namespace, label: str, error: Exception) -> None:
    """Persist an unexpected exception in the error log, best effort."""

    def record(store: Store) -> object:
        return record_unhandled(store, command=label, actor=_actor_named(args), error=error)

    _with_recording_store(args, record)


def _report_failure(
    args: argparse.Namespace,
    logger: FilteringBoundLogger,
    label: str,
    started: float,
    error: TruemarkError,
) -> int:
    """Print, record and count one typed failure; return its exit code."""
    if isinstance(error, PartialError):
        # Partial answers are never dressed as success: the full report
        # goes to stdout, the summary to stderr, and the exit code is 1.
        print(render_json(error.payload) if args.json else error.text)
        print(f"error [{error.code}]: {error.message}", file=sys.stderr)
        message = "command partial"
    elif args.json:
        print(render_json({"error": error.code, "message": error.message}))
        message = "command failed"
    else:
        print(f"error [{error.code}]: {error.message}", file=sys.stderr)
        message = "command failed"
    _record_failure(args, label, error)
    _finish(logger, label, started, ok=False, message=message, error_code=error.code)
    return error.exit_code


def _report_unhandled(
    args: argparse.Namespace,
    logger: FilteringBoundLogger,
    label: str,
    started: float,
    error: Exception,
) -> int:
    """Print, record and count one unexpected exception; exit 2.

    The traceback goes to the structured log (``exc_info``) for
    whoever operates the lab, while stdout/stderr keep the same
    stable shape as a typed failure and the error log gains an
    ``unhandled_error`` row naming the command and actor.
    """
    wrapped = InternalError(unhandled_message(error))
    if args.json:
        print(render_json({"error": wrapped.code, "message": wrapped.message}))
    else:
        print(f"error [{wrapped.code}]: {wrapped.message}", file=sys.stderr)
    log_event(
        logger,
        logging.ERROR,
        "command crashed",
        command=label,
        error=wrapped.code,
        exc_info=True,
    )
    # External tracking is opt-in (TRUEMARK_SENTRY_DSN) and a no-op
    # otherwise; the local error log below is written either way.
    capture_unhandled(error, command=label)
    flush_error_tracking()
    _record_unhandled(args, label, error)
    _finish(logger, label, started, ok=False, message="command crashed", error_code=wrapped.code)
    return wrapped.exit_code


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    handler: Handler | None = args.handler
    raw_handler: RawHandler | None = args.raw_handler
    label = _command_label(args)
    try:
        init_error_tracking()
    except TruemarkError as error:
        # A malformed DSN is an environment failure: refusing to
        # run beats silently losing the tracking the operator set.
        print(f"error [{error.code}]: {error.message}", file=sys.stderr)
        _record_failure(args, label, error)
        return error.exit_code
    try:
        logger = configure_logging(args.log_level, args.log_file)
    except TruemarkError as error:
        print(f"error [{error.code}]: {error.message}", file=sys.stderr)
        _record_failure(args, label, error)
        return error.exit_code
    except OSError as exc:
        # An unwritable log file is an environment failure, reported
        # and recorded like any other instead of a traceback.
        wrapped = InternalError(unhandled_message(exc))
        print(f"error [{wrapped.code}]: {wrapped.message}", file=sys.stderr)
        capture_unhandled(exc, command=label)
        flush_error_tracking()
        _record_unhandled(args, label, exc)
        return wrapped.exit_code
    started = time.monotonic()
    log_event(logger, logging.INFO, "command started", command=label)
    try:
        if raw_handler is not None:
            payload, text = raw_handler(args)
        elif handler is not None:
            with Store.open(args.db, create=args.command == "init") as store:
                payload, text = handler(store, args)
        else:  # pragma: no cover - every leaf registers one handler kind
            raise RuntimeError("command has no handler")
    except TruemarkError as error:
        return _report_failure(args, logger, label, started, error)
    except BrokenPipeError:
        # The reader closed stdout (``| head``); there is nowhere
        # left to report to, and it is not a lab failure to record.
        return 1
    except Exception as error:
        # Top-level boundary: anything a handler did not anticipate
        # still leaves typed, logged and recorded, never as a bare
        # traceback. KeyboardInterrupt/SystemExit are BaseExceptions
        # and deliberately pass through untouched.
        return _report_unhandled(args, logger, label, started, error)
    try:
        print(render_json(payload) if args.json else text)
    except BrokenPipeError:
        return 1
    _finish(logger, label, started, ok=True, message="command finished")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
