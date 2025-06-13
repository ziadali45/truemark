"""Certificate CLI commands."""

import argparse

from truemark import certificates, certificates_amend, verification, verification_check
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
    _register_verification(group)


def _register_verification(group: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    def issue_code(store: Store, args: argparse.Namespace) -> object:
        return verification.issue_code(
            store, actor=args.actor, certificate_id=args.id, issued_on=args.on
        )

    parser = cc.add_id_leaf(
        group,
        "verification-code",
        "issue a verification code",
        cc.fields_handler(issue_code),
        actor=True,
    )
    cc.add_on(parser)
    codes = cc.table_handler(
        lambda store, args: verification_check.list_codes(
            store, certificate_id=args.certificate, status=args.status, **cc.page_kwargs(args)
        ),
        cc.cols("id certificate_id code check_digits issued_on status"),
    )
    parser = cc.add_leaf(group, "verification-codes", "list verification codes", codes)
    parser.add_argument("--certificate", type=int)
    cc.add_status_filter(parser)
    cc.add_pagination(parser)
    qr = cc.fields_handler(lambda store, args: verification_check.qr_payload(store, args.id))
    cc.add_id_leaf(group, "verification-qr", "QR payload for a verification code", qr)

    def verify(store: Store, args: argparse.Namespace) -> object:
        return verification_check.verify_code(
            store, presented=args.code, checked_on=cc.as_of_text(args), channel=args.channel or ""
        )

    parser = cc.add_leaf(
        group,
        "verify",
        "check a presented verification code",
        cc.fields_handler(verify),
        as_of=True,
    )
    cc.add_flags(parser, ("--code",), ("--channel",))

    def revoke(store: Store, args: argparse.Namespace) -> object:
        return verification.revoke_code(
            store, actor=args.actor, code_id=args.id, revoked_on=args.on, reason=args.reason
        )

    parser = cc.add_id_leaf(
        group,
        "verification-revoke",
        "revoke a verification code",
        cc.fields_handler(revoke),
        actor=True,
    )
    cc.add_flags(parser, ("--reason",))
    cc.add_on(parser)
    summary = cc.fields_handler(lambda store, args: verification_check.verification_summary(store))
    cc.add_leaf(group, "verification-summary", "verification code and check totals", summary)
