"""Thin CLI: parse arguments, call the domain, format the result.

Exit codes: 0 answered, 1 negative/partial answer, 2 unusable input or
environment. Domain errors carry their own exit code and stable error code;
both are printed (JSON when ``--json`` is given, text on stderr otherwise)
so scripts never parse prose.
"""

import argparse
import logging
import os
import sys
import time
from collections.abc import Sequence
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
    cli_data_review,
    cli_documents,
    cli_entry_rules,
    cli_environment,
    cli_errors,
    cli_feedback,
    cli_forecast,
    cli_instruments,
    cli_intervals,
    cli_jobs,
    cli_loans,
    cli_measurements,
    cli_metrics,
    cli_nonconformances,
    cli_notifications,
    cli_oot,
    cli_portal,
    cli_pricing,
    cli_procedures,
    cli_proficiency,
    cli_quotations,
    cli_reports,
    cli_retention,
    cli_review,
    cli_risks,
    cli_roster,
    cli_sla,
    cli_snapshots,
    cli_standard_orders,
    cli_standards,
    cli_subcontract,
    cli_tax,
    cli_transfer,
)
from truemark.cli_common import Handler, RawHandler, add_leaf, fields_outcome
from truemark.error_events import record_error
from truemark.errors import PartialError, TruemarkError
from truemark.health import check_health
from truemark.logsetup import configure as configure_logging
from truemark.logsetup import log_event
from truemark.metrics import record_command
from truemark.render import render_json
from truemark.store import Store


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
    cli_actors.register(subparsers)
    cli_customers.register(subparsers)
    cli_currency.register(subparsers)
    cli_standards.register(subparsers)
    cli_standard_orders.register(subparsers)
    cli_tax.register(subparsers)
    cli_instruments.register(subparsers)
    cli_jobs.register(subparsers)
    cli_measurements.register(subparsers)
    cli_nonconformances.register(subparsers)
    cli_certificates.register(subparsers)
    cli_procedures.register(subparsers)
    cli_quotations.register(subparsers)
    cli_contracts.register(subparsers)
    cli_competencies.register(subparsers)
    cli_billing.register(subparsers)
    cli_environment.register(subparsers)
    cli_feedback.register(subparsers)
    cli_transfer.register(subparsers)
    cli_backup.register(subparsers)
    cli_branches.register(subparsers)
    cli_proficiency.register(subparsers)
    cli_activity.register(subparsers)
    cli_audit.register(subparsers)
    cli_capa.register(subparsers)
    cli_certifications.register(subparsers)
    cli_authorizations.register(subparsers)
    cli_documents.register(subparsers)
    cli_notifications.register(subparsers)
    cli_oot.register(subparsers)
    cli_checks.register(subparsers)
    cli_portal.register(subparsers)
    cli_retention.register(subparsers)
    cli_review.register(subparsers)
    cli_risks.register(subparsers)
    cli_reports.register(subparsers)
    cli_sla.register(subparsers)
    cli_snapshots.register(subparsers)
    cli_subcontract.register(subparsers)
    cli_metrics.register(subparsers)
    cli_intervals.register(subparsers)
    cli_loans.register(subparsers)
    cli_assets.register(subparsers)
    cli_accreditation.register(subparsers)
    cli_complaints.register(subparsers)
    cli_forecast.register(subparsers)
    cli_roster.register(subparsers)
    cli_pricing.register(subparsers)
    cli_budget_templates.register(subparsers)
    cli_data_review.register(subparsers)
    cli_consumables.register(subparsers)
    cli_errors.register(subparsers)
    cli_checklists.register(subparsers)
    cli_entry_rules.register(subparsers)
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


def _record_failure(args: argparse.Namespace, label: str, error: TruemarkError) -> None:
    """Persist a typed failure in the error log, best effort.

    Recording must never mask the original error: a missing or
    unreadable database simply leaves the failure unrecorded (it is
    still printed and counted). The actor is taken as named on the
    command line, registered or not.
    """
    if args.db == ":memory:" or not Path(args.db).exists():
        return
    try:
        with Store.open(args.db) as store:
            record_error(
                store,
                code=error.code,
                command=label,
                message=error.message,
                actor=getattr(args, "actor", "") or "",
                exit_code=error.exit_code,
            )
    except TruemarkError:
        return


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


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    handler: Handler | None = args.handler
    raw_handler: RawHandler | None = args.raw_handler
    label = _command_label(args)
    try:
        logger = configure_logging(args.log_level, args.log_file)
    except TruemarkError as error:
        print(f"error [{error.code}]: {error.message}", file=sys.stderr)
        _record_failure(args, label, error)
        return error.exit_code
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
    print(render_json(payload) if args.json else text)
    _finish(logger, label, started, ok=True, message="command finished")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
