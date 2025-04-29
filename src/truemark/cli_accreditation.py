"""Accreditation scope CLI commands."""

import argparse

from truemark import cli_common as cc
from truemark.accreditation import create_scope, get_scope
from truemark.accreditation_assessments import list_assessments, record_assessment
from truemark.accreditation_checks import check_claim, list_scopes, set_scope_status


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    group = cc.add_group(subparsers, "scope", "accreditation scope and CMC")
    create = cc.fields_handler(
        lambda store, args: create_scope(
            store,
            actor=args.actor,
            code=args.code,
            parameter=args.parameter,
            range_low=args.range_low,
            range_high=args.range_high,
            unit=args.unit,
            cmc_value=args.cmc,
            cmc_kind=args.cmc_kind,
            valid_from=args.valid_from,
            valid_to=args.valid_to,
            instrument_type=args.instrument_type,
            accrediting_body=args.body,
        )
    )
    parser = cc.add_leaf(group, "create", "add a scope entry", create, actor=True)
    cc.add_flags(
        parser,
        ("--code", "--parameter", "--range-low", "--range-high", "--unit", "--cmc", "--valid-from"),
        ("--valid-to", "--instrument-type", "--body"),
    )
    parser.add_argument("--cmc-kind", default="absolute", help="absolute or relative_ppm")
    listing = cc.table_handler(
        lambda store, args: list_scopes(
            store, parameter=args.parameter, status=args.status, **cc.page_kwargs(args)
        ),
        cc.cols("id code parameter range_low range_high unit cmc_value cmc_kind status"),
    )
    parser = cc.add_list_leaf(group, "list scope entries", listing)
    parser.add_argument("--parameter")
    cc.add_status_filter(parser)
    cc.add_show_leaf(group, "show one scope entry", get_scope)
    check = cc.fields_handler(
        lambda store, args: check_claim(
            store,
            parameter=args.parameter,
            value=args.value,
            unit=args.unit,
            claimed_uncertainty=args.uncertainty,
            on=cc.as_of_date(args),
        )
    )
    parser = cc.add_leaf(group, "check", "check a claim against scope and CMC", check)
    cc.add_flags(parser, ("--parameter", "--value", "--unit", "--uncertainty"))
    cc.add_as_of(parser)
    parser = cc.add_transition_leaf(
        group,
        "status",
        "suspend, restore or withdraw a scope entry",
        lambda store, args: set_scope_status(
            store, actor=args.actor, scope_id=args.id, status=args.status
        ),
        on=False,
    )
    cc.add_flags(parser, ("--status",))
    assess = cc.fields_handler(
        lambda store, args: record_assessment(
            store,
            actor=args.actor,
            scope_id=args.id,
            assessed_on=args.on,
            assessor=args.assessor,
            outcome=args.outcome,
            note=args.note,
            next_assessment_on=args.next_on,
        )
    )
    parser = cc.add_id_leaf(group, "assess", "record a scope assessment", assess, actor=True)
    cc.add_on(parser)
    cc.add_flags(parser, ("--assessor", "--outcome"), ("--next-on",))
    cc.add_note(parser)
    assessments = cc.table_handler(
        lambda store, args: list_assessments(store, args.id),
        cc.cols("id assessed_on assessor outcome next_assessment_on"),
    )
    cc.add_id_leaf(group, "assessments", "scope assessment history", assessments)
