"""Reference standard CLI commands.

Traceability leaves (chain, findings, impact) register into the
same group from cli_traceability; intermediate-check plans for a
standard live under the ``check`` group instead, since a plan may
equally target an equipment asset.
"""

import argparse

from truemark import cli_common as cc
from truemark import cli_traceability
from truemark.dates import optional_date
from truemark.standards import create_standard, get_standard, list_standards, retire_standard
from truemark.store import Store


def _create(store: Store, args: argparse.Namespace) -> object:
    return create_standard(
        store,
        actor=args.actor,
        code=args.code,
        name=args.name,
        serial=args.serial,
        traceability_ref=args.traceability,
        calibrated_on=args.calibrated_on,
        expires_on=args.expires_on,
        uncertainty=args.uncertainty,
        unit=args.unit,
    )


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    standards = cc.add_group(subparsers, "standard", "reference standards")
    cc.add_create_leaf(
        standards,
        "register a reference standard",
        _create,
        (
            "--code",
            "--name",
            "--serial",
            "--traceability",
            "--calibrated-on",
            "--expires-on",
            "--uncertainty",
            "--unit",
        ),
    )
    listing = cc.table_handler(
        lambda store, args: list_standards(
            store,
            expiring_before=optional_date("expiring_before", args.expiring_before),
            **cc.page_kwargs(args),
        ),
        cc.cols("id code name expires_on uncertainty unit active"),
    )
    parser = cc.add_list_leaf(standards, "list reference standards", listing)
    parser.add_argument("--expiring-before", help="only standards expiring by YYYY-MM-DD")
    cc.add_show_leaf(standards, "show one reference standard", get_standard)
    retire = cc.fields_handler(
        lambda store, args: retire_standard(store, actor=args.actor, standard_id=args.id)
    )
    cc.add_id_leaf(standards, "retire", "retire a reference standard", retire, actor=True)
    cli_traceability.register(standards)
