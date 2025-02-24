"""Certification and training CLI commands."""

import argparse

from truemark import certifications, certifications_report, training
from truemark import cli_common as cc
from truemark.store import Store


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    _register_certifications(subparsers)
    _register_training(subparsers)


def _register_certifications(
    subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]",
) -> None:
    group = cc.add_group(subparsers, "certification", "technician certifications")

    def record(store: Store, args: argparse.Namespace) -> object:
        return certifications.record_certification(
            store,
            actor=args.actor,
            code=args.code,
            technician_id=args.technician,
            title=args.title,
            issued_on=args.issued_on,
            expires_on=args.expires_on,
            issuer=args.issuer or "",
        )

    parser = cc.add_leaf(
        group, "record", "record a certification", cc.fields_handler(record), actor=True
    )
    cc.add_flags(parser, ("--code", "--title", "--issued-on", "--expires-on"), ("--issuer",))
    cc.add_id_arg(parser, "--technician", required=True)
    parser = cc.add_listing_leaf(
        group,
        "list certifications",
        lambda store, args: certifications.list_certifications(
            store, technician_id=args.technician, status=args.status, **cc.page_kwargs(args)
        ),
        ["id", "code", "technician_id", "title", "issuer", "expires_on", "status"],
        ("--status",),
    )
    cc.add_id_arg(parser, "--technician")
    revoke = cc.fields_handler(
        lambda store, args: certifications.revoke_certification(
            store,
            actor=args.actor,
            certification_id=args.id,
            revoked_on=args.on,
            reason=args.reason,
        )
    )
    parser = cc.add_id_leaf(group, "revoke", "revoke a certification", revoke, actor=True)
    cc.add_on(parser)
    parser.add_argument("--reason", required=True)
    parser = cc.add_table_leaf(
        group,
        "expiring",
        "credentials expiring soon",
        lambda store, args: certifications_report.expiring_credentials(
            store, as_of=cc.as_of_text(args), within_days=args.within_days
        ),
        ["kind", "code", "technician_code", "title", "expires_on", "days_left", "expired"],
    )
    cc.add_as_of(parser)
    cc.add_within_days(parser)
    coverage = cc.fields_handler(
        lambda store, args: certifications_report.credential_coverage(
            store, as_of=cc.as_of_text(args)
        )
    )
    parser = cc.add_leaf(group, "coverage", "current versus lapsed credentials", coverage)
    cc.add_as_of(parser)


def _register_training(
    subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]",
) -> None:
    group = cc.add_group(subparsers, "training", "technician training records")

    def record(store: Store, args: argparse.Namespace) -> object:
        return training.record_training(
            store,
            actor=args.actor,
            technician_id=args.technician,
            course=args.course,
            completed_on=args.completed_on,
            hours=args.hours,
            outcome=args.outcome,
            provider=args.provider or "",
            certificate_ref=args.certificate_ref or "",
        )

    parser = cc.add_leaf(
        group, "record", "record completed training", cc.fields_handler(record), actor=True
    )
    cc.add_flags(parser, ("--course", "--completed-on"), ("--provider", "--certificate-ref"))
    cc.add_id_arg(parser, "--technician", required=True)
    parser.add_argument("--hours", type=float, default=0.0)
    parser.add_argument("--outcome", default="attended", help="pass, fail or attended")
    listing = cc.table_handler(
        lambda store, args: training.list_training(
            store, technician_id=args.technician, **cc.page_kwargs(args)
        ),
        ["id", "technician_id", "course", "provider", "completed_on", "hours", "outcome"],
    )
    parser = cc.add_list_leaf(group, "list training records", listing)
    cc.add_id_arg(parser, "--technician")
    parser = cc.add_table_leaf(
        group,
        "summary",
        "training hours per technician",
        lambda store, args: training.training_summary(store, since=args.since),
        ["technician_code", "courses", "passed", "failed", "total_hours", "latest_on"],
    )
    parser.add_argument("--since", help="only training completed on/after YYYY-MM-DD")
