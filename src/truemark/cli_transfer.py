"""Import and export CLI commands.

A partial import prints the full per-row report on stdout, a summary on
stderr, and exits 1; a clean import exits 0. Exports go to a file with
``--output`` or to stdout as CSV/JSON text (``--json`` renders the rows).
"""

import argparse
from collections.abc import Callable
from datetime import date
from pathlib import Path

from truemark import bundle, export_more
from truemark.cli_common import Handler, add_group, add_leaf, fields_handler
from truemark.cli_jobs import parse_status
from truemark.dates import parse_date
from truemark.errors import PartialError
from truemark.export_entities import (
    export_certificates,
    export_due,
    export_invoices,
    export_jobs,
)
from truemark.exporting import ExportResult
from truemark.import_entities import import_customers, import_instruments, import_standards
from truemark.import_more import import_actors, import_environment, import_jobs
from truemark.importing import ImportReport
from truemark.store import Store

Importer = Callable[..., ImportReport]


def _render_report(report: ImportReport) -> str:
    lines = [
        f"{report.entity}: imported {report.imported} of {report.total}, failed {report.failed}"
    ]
    lines.extend(f"  created: {code}" for code in report.created)
    lines.extend(f"  row {error.row}: [{error.code}] {error.message}" for error in report.errors)
    return "\n".join(lines)


def _import_handler(importer: Importer) -> Handler:
    def handler(store: Store, args: argparse.Namespace) -> tuple[object, str]:
        report = importer(store, actor=args.actor, path=Path(args.file), file_format=args.format)
        text = _render_report(report)
        if report.failed:
            raise PartialError(
                f"{report.entity} import partial: {report.imported} imported, "
                f"{report.failed} refused",
                payload=report,
                text=text,
            )
        return report, text

    return handler


def _export_outcome(result: ExportResult) -> tuple[object, str]:
    if result.path is None:
        return list(result.data), result.content.rstrip("\n")
    payload = {
        "entity": result.entity,
        "format": result.format,
        "rows": result.rows,
        "path": result.path,
    }
    return payload, f"exported {result.rows} {result.entity} row(s) to {result.path}"


def _export_jobs(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    result = export_jobs(
        store,
        file_format=args.format,
        output=Path(args.output) if args.output else None,
        force=args.force,
        status=parse_status(args.status) if args.status else None,
    )
    return _export_outcome(result)


def _export_due(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    result = export_due(
        store,
        as_of=parse_date("as_of", args.as_of) if args.as_of else date.today(),
        within_days=args.within_days,
        file_format=args.format,
        output=Path(args.output) if args.output else None,
        force=args.force,
    )
    return _export_outcome(result)


def _simple_export(exporter: Callable[..., ExportResult]) -> Handler:
    def handler(store: Store, args: argparse.Namespace) -> tuple[object, str]:
        result = exporter(
            store,
            file_format=args.format,
            output=Path(args.output) if args.output else None,
            force=args.force,
        )
        return _export_outcome(result)

    return handler


def _import_bundle(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    report = bundle.import_bundle(store, actor=args.actor, path=Path(args.file))
    lines = [
        f"bundle: {report.created} created, {report.skipped} skipped, {report.conflicts} conflicts"
    ]
    lines.extend(
        f"  {item.outcome}: {item.entity} {item.code}"
        + (f" ({item.message})" if item.message else "")
        for item in report.items
    )
    text = "\n".join(lines)
    if report.conflicts:
        raise PartialError(
            f"bundle import partial: {report.created} created, {report.conflicts} conflicts",
            payload=report,
            text=text,
        )
    return report, text


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    imports = add_group(subparsers, "import", "import master data from CSV/JSON")
    for name, importer in (
        ("customers", import_customers),
        ("instruments", import_instruments),
        ("standards", import_standards),
        ("actors", import_actors),
        ("environment", import_environment),
        ("jobs", import_jobs),
    ):
        parser = add_leaf(imports, name, f"import {name}", _import_handler(importer), actor=True)
        parser.add_argument("--file", required=True, help="CSV or JSON file")
        parser.add_argument("--format", choices=("csv", "json"), help="default: by extension")
    parser = add_leaf(
        imports, "bundle", "import a v2 master-data bundle", _import_bundle, actor=True
    )
    parser.add_argument("--file", required=True, help="bundle JSON file")

    exports = add_group(subparsers, "export", "export records to CSV/JSON")
    parser = add_leaf(exports, "jobs", "export calibration jobs", _export_jobs)
    _export_args(parser)
    parser.add_argument("--status", help="only jobs in this status")
    parser = add_leaf(exports, "due", "export due instruments", _export_due)
    _export_args(parser)
    parser.add_argument("--as-of", help="YYYY-MM-DD (default today)")
    parser.add_argument("--within-days", type=int, default=30)
    bundle_export = fields_handler(
        lambda store, args: bundle.export_bundle(store, output=Path(args.output), force=args.force)
    )
    parser = add_leaf(exports, "bundle", "export a v2 master-data bundle", bundle_export)
    parser.add_argument("--output", required=True, help="bundle JSON file to write")
    parser.add_argument("--force", action="store_true", help="overwrite --output if it exists")
    for name, exporter, help_text in (
        ("certificates", export_certificates, "export certificates"),
        ("invoices", export_invoices, "export invoice lines"),
        ("quotations", export_more.export_quotations, "export quotation lines"),
        ("payments", export_more.export_payments, "export payments and credit notes"),
        ("actors", export_more.export_actors, "export registered actors"),
        ("environment", export_more.export_environment, "export condition readings"),
        ("custody", export_more.export_custody, "export custody events"),
        ("contracts", export_more.export_contracts, "export service contracts"),
        ("competencies", export_more.export_competencies, "export competencies"),
        ("reminders", export_more.export_reminders, "export payment reminders"),
    ):
        parser = add_leaf(exports, name, help_text, _simple_export(exporter))
        _export_args(parser)


def _export_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--format", choices=("csv", "json"), default="csv")
    parser.add_argument("--output", help="write to this file instead of stdout")
    parser.add_argument("--force", action="store_true", help="overwrite --output if it exists")
