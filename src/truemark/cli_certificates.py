"""Certificate CLI commands."""

import argparse

from truemark import certificates
from truemark.cli_common import (
    add_group,
    add_id_leaf,
    add_leaf,
    add_list_leaf,
    fields_outcome,
    page_kwargs,
    table_outcome,
)
from truemark.dates import parse_date
from truemark.jobs import get_job
from truemark.store import Store
from truemark.validation import parse_decimal


def _issue(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    certificate = certificates.issue_certificate(
        store,
        actor=args.actor,
        job_id=args.job,
        number=args.number,
        issued_on=args.issued_on,
        coverage_factor=parse_decimal("coverage_factor", args.coverage_factor),
    )
    return fields_outcome(certificate)


def _show(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    certificate = certificates.get_certificate(store, args.id)
    payload = {
        "certificate": certificate,
        "budget_components": certificates.list_snapshot_components(store, args.id),
    }
    return payload, fields_outcome(certificate)[1]


def _list(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    return table_outcome(
        certificates.list_certificates(store, **page_kwargs(args)),
        ["id", "job_id", "number", "issued_on", "result", "next_due_on"],
    )


def _check(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    decision = certificates.check_issuable(
        store, args.job, issued_on=parse_date("issued_on", args.issued_on)
    )
    rule = get_job(store, args.job).decision_rule
    payload = {
        "job_id": args.job,
        "issuable": True,
        "result": decision.value,
        "decision_rule": rule,
    }
    return payload, f"job {args.job} is issuable with result {decision.value} ({rule})"


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    group = add_group(subparsers, "certificate", "calibration certificates")
    parser = add_leaf(group, "issue", "issue a certificate", _issue, actor=True)
    parser.add_argument("--job", type=int, required=True)
    parser.add_argument("--number", required=True)
    parser.add_argument("--issued-on", required=True, help="YYYY-MM-DD")
    parser.add_argument("--coverage-factor", default="2", help="k for expanded uncertainty")
    add_list_leaf(group, "list certificates", _list)
    add_id_leaf(group, "show", "show a certificate and its budget snapshot", _show)
    parser = add_leaf(group, "check", "check whether a job can be certified", _check)
    parser.add_argument("--job", type=int, required=True)
    parser.add_argument("--issued-on", required=True, help="YYYY-MM-DD")
