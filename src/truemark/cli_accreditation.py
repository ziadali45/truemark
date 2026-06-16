"""Accreditation scope CLI commands."""

import argparse

from truemark import accreditation_readiness as readiness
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
    parser = cc.add_leaf(
        group,
        "create",
        "add a scope entry",
        create,
        actor=True,
        flags=(
            "--code",
            "--parameter",
            "--range-low",
            "--range-high",
            "--unit",
            "--cmc",
            "--valid-from",
        ),
        optional_flags=("--valid-to", "--instrument-type", "--body"),
    )
    parser.add_argument("--cmc-kind", default="absolute", help="absolute or relative_ppm")
    listing = cc.table_handler(
        lambda store, args: list_scopes(
            store, parameter=args.parameter, status=args.status, **cc.page_kwargs(args)
        ),
        cc.cols("id code parameter range_low range_high unit cmc_value cmc_kind status"),
    )
    parser = cc.add_list_leaf(group, "list scope entries", listing, status=True)
    parser.add_argument("--parameter")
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
    cc.add_leaf(
        group,
        "check",
        "check a claim against scope and CMC",
        check,
        as_of=True,
        flags=("--parameter", "--value", "--unit", "--uncertainty"),
    )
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
    cc.add_id_leaf(
        group,
        "assess",
        "record a scope assessment",
        assess,
        actor=True,
        on=True,
        note=True,
        flags=("--assessor", "--outcome"),
        optional_flags=("--next-on",),
    )
    assessments = cc.table_handler(
        lambda store, args: list_assessments(store, args.id),
        cc.cols("id assessed_on assessor outcome next_assessment_on"),
    )
    cc.add_id_leaf(group, "assessments", "scope assessment history", assessments)
    _register_readiness(group)


def _register_readiness(
    group: "argparse._SubParsersAction[argparse.ArgumentParser]",
) -> None:
    expiry = cc.add_table_leaf(
        group,
        "expiry",
        "active scopes by time left before validity ends",
        cc.producer(readiness.expiry_horizon, "as_of@ within_days"),
        cc.cols("scope_code parameter unit valid_to days_left bucket"),
        as_of=True,
    )
    expiry.add_argument("--within-days", type=int, help="renewal window in days")
    cc.add_table_leaf(
        group,
        "gaps",
        "holes in accredited coverage over an interval",
        cc.producer(readiness.coverage_gaps, "parameter unit range_low range_high as_of@"),
        cc.cols("parameter unit gap_low gap_high width"),
        as_of=True,
        flags=("--parameter", "--unit", "--range-low", "--range-high"),
    )
    cc.add_table_leaf(
        group,
        "coverage",
        "standing claim per parameter and unit",
        cc.producer(readiness.parameter_coverage, "as_of@"),
        cc.cols("parameter unit active_scopes suspended_scopes covered_low covered_high"),
        as_of=True,
    )
    cc.add_id_table_leaf(
        group,
        "cmc-profile",
        "CMC promised at the low, middle and high ends",
        cc.producer(readiness.cmc_profile, "scope_id:id"),
        cc.cols("scope_code at_value cmc cmc_kind coverage_factor"),
    )
    cc.add_table_leaf(
        group,
        "scorecard",
        "every scope judged ready, at-risk or not-ready",
        cc.producer(readiness.readiness_scorecard, "as_of@"),
        cc.cols("scope_code parameter status verdict reasons next_assessment_on"),
        as_of=True,
    )
    cc.add_leaf(
        group,
        "readiness-totals",
        "scorecard headline counts",
        cc.fields_handler(cc.producer(readiness.readiness_totals, "as_of@")),
        as_of=True,
    )
    cc.add_table_leaf(
        group,
        "branch-coverage",
        "standing claim per branch",
        cc.producer(readiness.branch_coverage, "as_of@"),
        cc.cols("branch_code active_scopes suspended_scopes parameters nearest_expiry"),
        as_of=True,
    )
    cc.add_table_leaf(
        group,
        "body-coverage",
        "claims grouped by accrediting body",
        cc.producer(readiness.body_coverage, "as_of@"),
        cc.cols("accrediting_body scopes active_scopes nearest_expiry certificate_refs"),
        as_of=True,
    )
    cc.add_table_leaf(
        group,
        "assessment-cadence",
        "how regularly each scope is assessed",
        cc.producer(readiness.assessment_cadence, "as_of@"),
        cc.cols("scope_code assessments last_assessed_on next_assessment_on state"),
        as_of=True,
    )
    renewal = cc.add_table_leaf(
        group,
        "renewal-plan",
        "dated renewal tasks per expiring scope",
        cc.producer(readiness.renewal_plan, "as_of@ within_days"),
        cc.cols("scope_code task due_on days_left overdue"),
        as_of=True,
    )
    renewal.add_argument("--within-days", type=int, default=365, help="expiry window")
    cc.add_table_leaf(
        group,
        "assessment-outcomes",
        "assessment outcomes across scopes, adverse first",
        cc.producer(readiness.assessment_outcomes, ""),
        cc.cols("outcome assessments scopes latest_on share_pct"),
    )
    cc.add_table_leaf(
        group,
        "certificates",
        "scopes grouped by certificate reference",
        cc.producer(readiness.certificate_register, "as_of@"),
        cc.cols("certificate_ref accrediting_body scopes nearest_expiry verdict"),
        as_of=True,
    )
