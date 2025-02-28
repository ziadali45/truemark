"""Procedure authorization CLI commands."""

import argparse

from truemark import authorizations, authorizations_report
from truemark import cli_common as cc
from truemark.store import Store


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    group = cc.add_group(subparsers, "authorization", "procedure authorizations")

    def grant(store: Store, args: argparse.Namespace) -> object:
        return authorizations.authorize(
            store,
            actor=args.actor,
            technician_id=args.technician,
            procedure_id=args.procedure,
            authorized_on=args.authorized_on,
            expires_on=args.expires_on,
        )

    parser = cc.add_leaf(
        group,
        "grant",
        "authorize a technician for a procedure",
        cc.fields_handler(grant),
        actor=True,
    )
    cc.add_flags(parser, ("--authorized-on", "--expires-on"))
    cc.add_id_arg(parser, "--technician", required=True)
    cc.add_procedure_arg(parser)
    status = cc.fields_handler(
        lambda store, args: authorizations.set_authorization_status(
            store,
            actor=args.actor,
            authorization_id=args.id,
            status=args.status,
            reason=args.reason or "",
        )
    )
    parser = cc.add_id_leaf(group, "status", "suspend, revoke or reinstate", status, actor=True)
    parser.add_argument("--status", required=True, help="active, suspended or revoked")
    parser.add_argument("--reason")
    parser = cc.add_table_leaf(
        group,
        "matrix",
        "authorization matrix",
        lambda store, args: authorizations_report.authorization_matrix(
            store, as_of=cc.as_of_text(args)
        ),
        ["procedure_code", "technician_code", "status", "expires_on", "current"],
    )
    cc.add_as_of(parser)
    gaps = cc.fields_handler(
        lambda store, args: {
            "procedures": authorizations_report.unauthorized_procedures(
                store, as_of=cc.as_of_text(args)
            )
        }
    )
    parser = cc.add_leaf(group, "gaps", "procedures with nobody authorized", gaps)
    cc.add_as_of(parser)
