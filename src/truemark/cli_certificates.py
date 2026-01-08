"""Certificate CLI commands.

Issuing snapshots the uncertainty budget and traceability chain;
amendments and reissues supersede rather than edit, and
verification codes let a customer check a presented
certificate against the register, resolving superseded
certificates to the one now in force.
"""

import argparse

from truemark import (
    certificate_signature_verify,
    certificate_signing,
    certificates,
    certificates_amend,
    certificates_reissue,
    verification,
    verification_check,
    verification_public,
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


def _verify(store: Store, args: argparse.Namespace) -> object:
    return verification_check.verify_code(
        store, presented=args.code, checked_on=cc.as_of_text(args), channel=args.channel or ""
    )


def _public_lookup(store: Store, args: argparse.Namespace) -> object:
    return verification_public.public_lookup(store, number=args.number, as_of=cc.as_of_text(args))


def register(
    subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]",
) -> None:
    group = cc.add_group(subparsers, "certificate", "calibration certificates")
    cc.register_leaves(
        group,
        [
            cc.leaf(
                "issue",
                "issue a certificate",
                _issue,
                actor=True,
                required_ids=("--job",),
                flags=("--number", "--issued-on"),
                optional_flags=("--coverage-factor",),
            ),
            cc.leaf(
                "verify",
                "check a presented verification code",
                _verify,
                as_of=True,
                flags=("--code",),
                optional_flags=("--channel",),
            ),
            cc.leaf(
                "public-lookup",
                "public-safe certificate status by number",
                _public_lookup,
                as_of=True,
                flags=("--number",),
            ),
            cc.leaf(
                "verification-summary",
                "verification code and check totals",
                cc.producer(verification_check.verification_summary, ""),
            ),
            cc.leaf(
                "signature-summary",
                "certificate signing coverage totals",
                cc.producer(certificate_signature_verify.signature_summary, ""),
            ),
        ],
    )
    cc.add_leaf(
        group,
        "check",
        "check whether a job can be certified",
        _check,
        required_ids=("--job",),
        flags=("--issued-on",),
    )
    _register_tables(group)
    _register_id_leaves(group)


def _register_tables(
    group: "argparse._SubParsersAction[argparse.ArgumentParser]",
) -> None:
    cc.register_tables(
        group,
        [
            cc.table(
                "list",
                "list certificates",
                lambda store, args: certificates.list_certificates(
                    store, status=args.status, **cc.page_kwargs(args)
                ),
                "id job_id number issued_on result next_due_on status",
                status=True,
                paged=True,
            ),
            cc.table(
                "circulation",
                "superseded certificates still being presented",
                lambda store, args: certificates_reissue.circulation_report(
                    store, since=args.since, **cc.page_kwargs(args)
                ),
                "number superseded_on current_number presentations last_presented_on",
                paged=True,
                optional_flags=("--since",),
            ),
            cc.table(
                "verification-codes",
                "list verification codes",
                lambda store, args: verification_check.list_codes(
                    store,
                    certificate_id=args.certificate,
                    status=args.status,
                    **cc.page_kwargs(args),
                ),
                "id certificate_id code check_digits issued_on status",
                status=True,
                paged=True,
                ids=("--certificate",),
            ),
        ],
    )
    cc.register_tables(
        group,
        [
            cc.table(
                "chain",
                "amendment chain for a certificate",
                lambda store, args: certificates_amend.certificate_chain(store, args.id),
                "id number issued_on status amendment_reason",
            ),
            cc.table(
                "lineage",
                "full supersede lineage for a certificate",
                lambda store, args: certificates_reissue.lineage(store, args.id),
                "position number issued_on status reissue_kind"
                " supersedes_number superseded_by_number is_current",
            ),
            cc.table(
                "signature-chain",
                "signature verdict for every chain link",
                lambda store, args: certificate_signature_verify.verify_chain(store, args.id),
                "number certificate_status verdict detail key_id signed_on signed_by",
            ),
        ],
        id_scoped=True,
    )


def _register_id_leaves(
    group: "argparse._SubParsersAction[argparse.ArgumentParser]",
) -> None:
    amend = "actor certificate_id:id number issued_on reason"
    reissue = "actor certificate_id:id kind~reissue number issued_on reason"
    cc.register_leaves(
        group,
        [
            cc.leaf(
                "amend",
                "supersede with a corrected certificate",
                cc.producer(certificates_amend.amend_certificate, amend),
                actor=True,
                flags=("--number", "--issued-on", "--reason"),
            ),
            cc.leaf(
                "reissue",
                "supersede with a reissued certificate",
                cc.producer(certificates_reissue.reissue_certificate, reissue),
                actor=True,
                flags=("--number", "--issued-on", "--reason"),
                optional_flags=("--kind",),
            ),
            cc.leaf(
                "void",
                "void a certificate",
                cc.producer(certificates_amend.void_certificate, "actor certificate_id:id reason"),
                actor=True,
                flags=("--reason",),
            ),
            cc.leaf(
                "verification-code",
                "issue a verification code",
                cc.producer(verification.issue_code, "actor certificate_id:id issued_on:on"),
                actor=True,
                on=True,
            ),
            cc.leaf(
                "verification-qr",
                "QR payload for a verification code",
                cc.producer(verification_check.qr_payload, "code_id:id"),
            ),
            cc.leaf(
                "verification-revoke",
                "revoke a verification code",
                cc.producer(verification.revoke_code, "actor code_id:id revoked_on:on reason"),
                actor=True,
                on=True,
                flags=("--reason",),
            ),
            cc.leaf(
                "sign",
                "HMAC-sign a certificate payload",
                cc.producer(
                    certificate_signing.sign_certificate,
                    "actor certificate_id:id signed_on:on",
                ),
                actor=True,
                on=True,
            ),
            cc.leaf(
                "signature",
                "verify a certificate signature",
                cc.producer(certificate_signature_verify.verify_certificate, "certificate_id:id"),
            ),
        ],
        id_scoped=True,
    )
    cc.add_id_leaf(group, "show", "show a certificate and its budget snapshot", _show)
