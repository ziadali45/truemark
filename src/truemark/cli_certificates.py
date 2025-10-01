"""Certificate CLI commands.

Issuing snapshots the uncertainty budget and traceability chain;
amendments supersede rather than edit, and verification codes let
a customer check a presented certificate against the register.
"""

import argparse

from truemark import (
    certificates,
    certificates_amend,
    certificates_reissue,
    verification,
    verification_check,
)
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
        coverage_factor=parse_decimal("coverage_factor", args.coverage_factor or "2"),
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
    cc.add_leaf(
        group,
        "issue",
        "issue a certificate",
        cc.fields_handler(_issue),
        actor=True,
        required_ids=("--job",),
        flags=("--number", "--issued-on"),
        optional_flags=("--coverage-factor",),
    )
    listing = cc.table_handler(
        lambda store, args: certificates.list_certificates(
            store, status=args.status, **cc.page_kwargs(args)
        ),
        cc.cols("id job_id number issued_on result next_due_on status"),
    )
    cc.add_list_leaf(group, "list certificates", listing, status=True)
    cc.add_id_leaf(group, "show", "show a certificate and its budget snapshot", _show)
    cc.add_leaf(
        group,
        "check",
        "check whether a job can be certified",
        _check,
        required_ids=("--job",),
        flags=("--issued-on",),
    )

    amend = cc.producer(
        certificates_amend.amend_certificate,
        "actor certificate_id:id number issued_on reason",
    )
    cc.add_id_leaf(
        group,
        "amend",
        "supersede with a corrected certificate",
        cc.fields_handler(amend),
        actor=True,
        flags=("--number", "--issued-on", "--reason"),
    )
    void = cc.fields_handler(
        lambda store, args: certificates_amend.void_certificate(
            store, actor=args.actor, certificate_id=args.id, reason=args.reason
        )
    )
    cc.add_id_leaf(group, "void", "void a certificate", void, actor=True, flags=("--reason",))
    cc.add_id_table_leaf(
        group,
        "chain",
        "amendment chain for a certificate",
        lambda store, args: certificates_amend.certificate_chain(store, args.id),
        cc.cols("id number issued_on status amendment_reason"),
    )
    _register_reissue(group)
    _register_verification(group)


def _register_reissue(
    group: "argparse._SubParsersAction[argparse.ArgumentParser]",
) -> None:
    reissue = cc.producer(
        certificates_reissue.reissue_certificate,
        "actor certificate_id:id kind~reissue number issued_on reason",
    )
    cc.add_id_leaf(
        group,
        "reissue",
        "supersede with a reissued certificate",
        cc.fields_handler(reissue),
        actor=True,
        flags=("--number", "--issued-on", "--reason"),
        optional_flags=("--kind",),
    )
    cc.add_id_table_leaf(
        group,
        "lineage",
        "full supersede lineage for a certificate",
        lambda store, args: certificates_reissue.lineage(store, args.id),
        cc.cols(
            "position number issued_on status reissue_kind"
            " supersedes_number superseded_by_number is_current"
        ),
    )
    circulation = cc.table_handler(
        lambda store, args: certificates_reissue.circulation_report(
            store, since=args.since, **cc.page_kwargs(args)
        ),
        cc.cols("number superseded_on current_number presentations last_presented_on"),
    )
    parser = cc.add_leaf(
        group,
        "circulation",
        "superseded certificates still being presented",
        circulation,
        paged=True,
        optional_flags=("--since",),
    )
    parser.set_defaults(since=None)


def _register_verification(group: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    def issue_code(store: Store, args: argparse.Namespace) -> object:
        return verification.issue_code(
            store, actor=args.actor, certificate_id=args.id, issued_on=args.on
        )

    cc.add_id_leaf(
        group,
        "verification-code",
        "issue a verification code",
        cc.fields_handler(issue_code),
        actor=True,
        on=True,
    )
    codes = cc.table_handler(
        lambda store, args: verification_check.list_codes(
            store, certificate_id=args.certificate, status=args.status, **cc.page_kwargs(args)
        ),
        cc.cols("id certificate_id code check_digits issued_on status"),
    )
    cc.add_leaf(
        group,
        "verification-codes",
        "list verification codes",
        codes,
        status=True,
        paged=True,
        ids=("--certificate",),
    )
    qr = cc.fields_handler(lambda store, args: verification_check.qr_payload(store, args.id))
    cc.add_id_leaf(group, "verification-qr", "QR payload for a verification code", qr)

    def verify(store: Store, args: argparse.Namespace) -> object:
        return verification_check.verify_code(
            store, presented=args.code, checked_on=cc.as_of_text(args), channel=args.channel or ""
        )

    cc.add_leaf(
        group,
        "verify",
        "check a presented verification code",
        cc.fields_handler(verify),
        as_of=True,
        flags=("--code",),
        optional_flags=("--channel",),
    )

    def revoke(store: Store, args: argparse.Namespace) -> object:
        return verification.revoke_code(
            store, actor=args.actor, code_id=args.id, revoked_on=args.on, reason=args.reason
        )

    cc.add_id_leaf(
        group,
        "verification-revoke",
        "revoke a verification code",
        cc.fields_handler(revoke),
        actor=True,
        on=True,
        flags=("--reason",),
    )
    summary = cc.fields_handler(lambda store, args: verification_check.verification_summary(store))
    cc.add_leaf(group, "verification-summary", "verification code and check totals", summary)
