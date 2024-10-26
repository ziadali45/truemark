"""Certificate CLI commands."""

import argparse

from truemark.certificates import check_issuable, issue_certificate, list_certificates
from truemark.cli_common import (
    add_group,
    add_leaf,
    add_pagination,
    fields_outcome,
    page_kwargs,
    table_outcome,
)
from truemark.dates import parse_date
from truemark.store import Store


def _issue(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    certificate = issue_certificate(
        store,
        actor=args.actor,
        job_id=args.job,
        number=args.number,
        issued_on=args.issued_on,
    )
    return fields_outcome(certificate)


def _list(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    return table_outcome(
        list_certificates(store, **page_kwargs(args)),
        ["id", "job_id", "number", "issued_on", "result", "next_due_on"],
    )


def _check(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    decision = check_issuable(store, args.job, issued_on=parse_date("issued_on", args.issued_on))
    payload = {"job_id": args.job, "issuable": True, "result": decision.value}
    return payload, f"job {args.job} is issuable with result {decision.value}"


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    group = add_group(subparsers, "certificate", "calibration certificates")
    parser = add_leaf(group, "issue", "issue a certificate", _issue, actor=True)
    parser.add_argument("--job", type=int, required=True)
    parser.add_argument("--number", required=True)
    parser.add_argument("--issued-on", required=True, help="YYYY-MM-DD")
    parser = add_leaf(group, "list", "list certificates", _list)
    add_pagination(parser)
    parser = add_leaf(group, "check", "check whether a job can be certified", _check)
    parser.add_argument("--job", type=int, required=True)
    parser.add_argument("--issued-on", required=True, help="YYYY-MM-DD")
