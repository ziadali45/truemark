"""Certification and training CLI commands."""

import argparse

from truemark import (
    certifications,
    certifications_analytics,
    certifications_report,
    training,
    training_analytics,
)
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

    cc.add_leaf(
        group,
        "record",
        "record a certification",
        cc.fields_handler(record),
        actor=True,
        flags=("--code", "--title", "--issued-on", "--expires-on"),
        optional_flags=("--issuer",),
        required_ids=("--technician",),
    )
    parser = cc.add_listing_leaf(
        group,
        "list certifications",
        cc.producer(
            certifications.list_certifications, "technician_id:technician status limit offset"
        ),
        ["id", "code", "technician_id", "title", "issuer", "expires_on", "status"],
        ("--status",),
    )
    cc.add_id_arg(parser, "--technician")
    revoke = cc.fields_handler(
        cc.producer(
            certifications.revoke_certification, "actor certification_id:id revoked_on:on reason"
        )
    )
    parser = cc.add_id_leaf(group, "revoke", "revoke a certification", revoke, actor=True, on=True)
    parser.add_argument("--reason", required=True)
    cc.add_table_leaf(
        group,
        "expiring",
        "credentials expiring soon",
        cc.producer(certifications_report.expiring_credentials, "as_of@ within_days"),
        ["kind", "code", "technician_code", "title", "expires_on", "days_left", "expired"],
        as_of=True,
        within_days=90,
    )
    coverage = cc.fields_handler(cc.producer(certifications_report.credential_coverage, "as_of@"))
    cc.add_leaf(group, "coverage", "current versus lapsed credentials", coverage, as_of=True)
    cc.tables(
        group,
        cc.table(
            "issuers",
            "credentials by awarding body",
            cc.producer(certifications_analytics.issuer_mix, "as_of@"),
            "issuer certifications current technicians share_pct verdict",
            as_of=True,
        ),
        cc.table(
            "titles",
            "current holders per qualification title",
            cc.producer(certifications_analytics.title_coverage, "as_of@"),
            "title current_holders lapsed_holders nearest_expiry verdict",
            as_of=True,
        ),
        cc.table(
            "portfolios",
            "credential standing per technician",
            cc.producer(certifications_analytics.technician_portfolio, "as_of@"),
            "technician_id current lapsed revoked titles nearest_expiry verdict",
            as_of=True,
        ),
        cc.table(
            "validity",
            "credential term length per title",
            cc.producer(certifications_analytics.validity_profile, ""),
            "title certifications median_term_days shortest_term_days longest_term_days verdict",
        ),
        cc.table(
            "revocations",
            "revoked credentials by title",
            cc.producer(certifications_analytics.revocation_profile, ""),
            "title revoked technicians latest_revoked_on reasons verdict",
        ),
    )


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
        group,
        "record",
        "record completed training",
        cc.fields_handler(record),
        actor=True,
        flags=("--course", "--completed-on"),
        optional_flags=("--provider", "--certificate-ref"),
        required_ids=("--technician",),
    )
    parser.add_argument("--hours", type=float, default=0.0)
    parser.add_argument("--outcome", default="attended", help="pass, fail or attended")
    listing = cc.table_handler(
        cc.producer(training.list_training, "technician_id:technician limit offset"),
        ["id", "technician_id", "course", "provider", "completed_on", "hours", "outcome"],
    )
    parser = cc.add_list_leaf(group, "list training records", listing)
    cc.add_id_arg(parser, "--technician")
    parser = cc.add_table_leaf(
        group,
        "summary",
        "training hours per technician",
        cc.producer(training.training_summary, "since"),
        ["technician_code", "courses", "passed", "failed", "total_hours", "latest_on"],
    )
    parser.add_argument("--since", help="only training completed on/after YYYY-MM-DD")
    cc.tables(
        group,
        cc.table(
            "providers",
            "training volume and pass rate per provider",
            cc.producer(training_analytics.provider_mix, ""),
            "provider records technicians hours pass_pct verdict",
        ),
        cc.table(
            "courses",
            "pass and fail pattern per course",
            cc.producer(training_analytics.course_outcomes, ""),
            "course attempts passed failed attended_only pass_pct verdict",
        ),
        cc.table(
            "recency",
            "how long since each technician trained",
            cc.producer(training_analytics.training_recency, "as_of@"),
            "technician_id records latest_on days_since hours_last_year verdict",
            as_of=True,
        ),
        cc.table(
            "certificate-gaps",
            "passes without a certificate reference",
            cc.producer(training_analytics.certificate_gaps, ""),
            "course passed missing_certificate_ref complete_pct verdict",
        ),
        cc.table(
            "concentration",
            "training hours share per technician",
            cc.producer(training_analytics.hours_concentration, ""),
            "technician_id total_hours share_pct courses verdict",
        ),
    )
