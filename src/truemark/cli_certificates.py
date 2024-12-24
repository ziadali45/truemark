"""Certificate CLI commands."""

import argparse

from truemark import certificates, certificates_amend
from truemark import cli_common as cc
from truemark.dates import parse_date
from truemark.jobs import get_job
from truemark.store import Store
from truemark.validation import parse_decimal


def _issue(store: Store, args: argparse.Namespace) -> object:
    return certificates.issue_certificate(
        store,
        actor=args.actor,
        job_id=args.job,
        number=args.number,
        issued_on=args.issued_on,
        coverage_factor=parse_decimal("coverage_factor", args.coverage_factor),
    )


def _show(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    certificate = certificates.get_certificate(store, args.id)
    payload = {
        "certificate": certificate,
        "budget_components": certificates.list_snapshot_components(store, args.id),
        "chain_length": len(certificates_amend.certificate_chain(store, args.id)),
        "is_current": certificate.status == "current",
        "amended": certificate.supersedes_id is not None,
    }
    return payload, cc.fields_outcome(certificate)[1]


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
    group = cc.add_group(subparsers, "certificate", "calibration certificates")
    parser = cc.add_leaf(
        group, "issue", "issue a certificate", cc.fields_handler(_issue), actor=True
    )
    parser.add_argument("--job", type=int, required=True)
    parser.add_argument("--number", required=True)
    parser.add_argument("--issued-on", required=True, help="YYYY-MM-DD")
    parser.add_argument("--coverage-factor", default="2", help="k for expanded uncertainty")
    listing = cc.table_handler(
        lambda store, args: certificates.list_certificates(
            store, status=args.status, **cc.page_kwargs(args)
        ),
        ["id", "job_id", "number", "issued_on", "result", "next_due_on", "status"],
    )
    parser = cc.add_list_leaf(group, "list certificates", listing)
    parser.add_argument("--status", choices=("current", "superseded", "void"))
    cc.add_id_leaf(group, "show", "show a certificate and its budget snapshot", _show)
    parser = cc.add_leaf(group, "check", "check whether a job can be certified", _check)
    parser.add_argument("--job", type=int, required=True)
    parser.add_argument("--issued-on", required=True, help="YYYY-MM-DD")

    def amend(store: Store, args: argparse.Namespace) -> object:
        return certificates_amend.amend_certificate(
            store,
            actor=args.actor,
            certificate_id=args.id,
            number=args.number,
            issued_on=args.issued_on,
            reason=args.reason,
        )

    parser = cc.add_id_leaf(
        group,
        "amend",
        "supersede with a corrected certificate",
        cc.fields_handler(amend),
        actor=True,
    )
    for flag in ("--number", "--issued-on", "--reason"):
        parser.add_argument(flag, required=True)
    void = cc.fields_handler(
        lambda store, args: certificates_amend.void_certificate(
            store, actor=args.actor, certificate_id=args.id, reason=args.reason
        )
    )
    parser = cc.add_id_leaf(group, "void", "void a certificate", void, actor=True)
    parser.add_argument("--reason", required=True)
    chain = cc.table_handler(
        lambda store, args: certificates_amend.certificate_chain(store, args.id),
        ["id", "number", "issued_on", "status", "amendment_reason"],
    )
    cc.add_id_leaf(group, "chain", "amendment chain for a certificate", chain)
