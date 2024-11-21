"""Traceability chain and recall CLI commands (under ``standard``)."""

import argparse

from truemark import recall, recall_impact, traceability
from truemark.cli_common import add_id_leaf, add_leaf, fields_outcome, table_outcome
from truemark.nonconformances import parse_severity
from truemark.standards import set_parent_standard
from truemark.store import Store


def _set_parent(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    parent_id = None if args.clear else args.parent
    return fields_outcome(
        set_parent_standard(store, actor=args.actor, standard_id=args.id, parent_id=parent_id)
    )


def _chain(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    return table_outcome(
        traceability.chain(store, args.id),
        ["depth", "code", "traceability_ref", "calibrated_on", "expires_on", "active", "is_root"],
    )


def _finding(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    return fields_outcome(
        recall.record_finding(
            store,
            actor=args.actor,
            code=args.code,
            standard_id=args.standard,
            found_on=args.found_on,
            deviation=args.deviation,
            description=args.description,
        )
    )


def _findings(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    return table_outcome(
        recall.list_findings(store, standard_id=args.standard, open_only=args.open_only),
        ["id", "code", "standard_id", "found_on", "deviation", "status"],
    )


def _impact(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    report = recall_impact.impact(store, args.id)
    text = (
        f"finding {report.finding.code} on {report.standard_code}: "
        f"{len(report.certificates)} certificate(s), {len(report.jobs)} job(s), "
        f"customers: {', '.join(report.customers) or 'none'} "
        f"(window {report.window_start} to {report.window_end})"
    )
    return report, text


def _raise(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    result = recall_impact.raise_nonconformances(
        store, actor=args.actor, finding_id=args.id, severity=parse_severity(args.severity)
    )
    text = f"created {len(result.created)}, skipped {len(result.skipped_existing)} existing"
    return result, text


def _close_finding(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    return fields_outcome(
        recall.close_finding(
            store,
            actor=args.actor,
            finding_id=args.id,
            resolution=args.resolution,
            closed_on=args.closed_on,
        )
    )


def register(standards: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    parser = add_id_leaf(
        standards, "set-parent", "link to the calibrating standard", _set_parent, actor=True
    )
    parser.add_argument("--parent", type=int, help="parent standard id")
    parser.add_argument("--clear", action="store_true", help="make this standard a chain root")
    add_id_leaf(standards, "chain", "show the traceability chain to the root", _chain)
    parser = add_leaf(
        standards, "finding", "record an out-of-tolerance finding", _finding, actor=True
    )
    parser.add_argument("--code", required=True)
    parser.add_argument("--standard", type=int, required=True)
    parser.add_argument("--found-on", required=True, help="YYYY-MM-DD")
    parser.add_argument("--deviation", required=True, help="signed deviation, e.g. 0.021")
    parser.add_argument("--description", required=True)
    parser = add_leaf(standards, "findings", "list out-of-tolerance findings", _findings)
    parser.add_argument("--standard", type=int)
    parser.add_argument("--open-only", action="store_true")
    add_id_leaf(standards, "impact", "recall impact of a finding", _impact)
    parser = add_id_leaf(
        standards, "raise-recall", "raise nonconformances for a finding", _raise, actor=True
    )
    parser.add_argument("--severity", default="major")
    parser = add_id_leaf(
        standards, "close-finding", "close an out-of-tolerance finding", _close_finding, actor=True
    )
    parser.add_argument("--resolution", required=True)
    parser.add_argument("--closed-on", required=True, help="YYYY-MM-DD")
