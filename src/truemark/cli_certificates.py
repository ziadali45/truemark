"""Certificate CLI commands."""

import argparse

from truemark.certificates import issue_certificate
from truemark.cli_common import add_group, add_leaf
from truemark.render import render_fields
from truemark.store import Store


def _issue(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    certificate = issue_certificate(
        store,
        actor=args.actor,
        job_id=args.job,
        number=args.number,
        issued_on=args.issued_on,
    )
    return certificate, render_fields(certificate)


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    group = add_group(subparsers, "certificate", "calibration certificates")
    parser = add_leaf(group, "issue", "issue a certificate", _issue, actor=True)
    parser.add_argument("--job", type=int, required=True)
    parser.add_argument("--number", required=True)
    parser.add_argument("--issued-on", required=True, help="YYYY-MM-DD")
