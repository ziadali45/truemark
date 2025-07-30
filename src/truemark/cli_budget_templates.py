"""Budget template CLI commands."""

import argparse

from truemark import budget_template_use as template_use
from truemark import cli_common as cc
from truemark.budget_template_apply import approve_template, evaluate_template, retire_template
from truemark.budget_template_components import add_template_component, template_components
from truemark.budget_templates import create_template, get_template, list_templates


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    group = cc.add_group(subparsers, "budget-template", "uncertainty budget templates")
    create = cc.add_create_leaf(
        group,
        "draft a budget template",
        lambda store, args: create_template(
            store,
            actor=args.actor,
            code=args.code,
            parameter=args.parameter,
            unit=args.unit,
            range_low=args.range_low,
            range_high=args.range_high,
            coverage_factor=args.coverage_factor or "2",
            note=args.note,
        ),
        ("--code", "--parameter", "--unit", "--range-low", "--range-high"),
    )
    cc.add_flags(create, optional=("--coverage-factor", "--note"))
    cc.add_listing_leaf(
        group,
        "list budget templates",
        lambda store, args: list_templates(
            store, status=args.status, parameter=args.parameter, **cc.page_kwargs(args)
        ),
        cc.cols("id code parameter unit range_low range_high status approved_by"),
        filter_flags=("--status", "--parameter"),
    )
    cc.add_show_leaf(group, "show one budget template", get_template)
    component = cc.add_id_leaf(
        group,
        "add-component",
        "add a component to a draft template",
        cc.fields_handler(
            lambda store, args: add_template_component(
                store,
                actor=args.actor,
                template_id=args.id,
                name=args.name,
                kind=args.kind,
                distribution=args.distribution,
                estimate=args.estimate,
                sensitivity=args.sensitivity or "1",
                degrees_of_freedom=args.degrees_of_freedom,
                source=args.source,
            )
        ),
        actor=True,
        flags=("--name", "--kind", "--distribution", "--estimate"),
        optional_flags=("--sensitivity", "--source"),
    )
    component.add_argument("--degrees-of-freedom", type=int)
    cc.add_id_table_leaf(
        group,
        "components",
        "components of a template",
        lambda store, args: template_components(store, args.id),
        cc.cols("id name kind distribution estimate sensitivity degrees_of_freedom source"),
    )
    cc.add_transition_leaf(
        group,
        "approve",
        "approve a draft template",
        lambda store, args: approve_template(
            store, actor=args.actor, template_id=args.id, on=args.on
        ),
    )
    cc.add_transition_leaf(
        group,
        "retire",
        "retire an approved template",
        lambda store, args: retire_template(store, actor=args.actor, template_id=args.id),
        on=False,
    )
    cc.add_id_leaf(
        group,
        "evaluate",
        "combined and expanded uncertainty",
        cc.fields_handler(lambda store, args: evaluate_template(store, args.id)),
    )
    apply = cc.add_id_leaf(
        group,
        "apply",
        "copy template into a procedure budget",
        cc.fields_handler(
            lambda store, args: template_use.apply_template(
                store,
                actor=args.actor,
                template_id=args.id,
                procedure_id=args.procedure,
                on=args.on,
                replace=args.replace,
            )
        ),
        actor=True,
        on=True,
    )
    apply.add_argument("--procedure", type=int, required=True)
    apply.add_argument("--replace", action="store_true", help="overwrite existing components")
    cc.add_leaf(
        group,
        "applications",
        "template applications",
        cc.table_handler(
            lambda store, args: template_use.template_applications(
                store, procedure_id=args.procedure
            ),
            cc.cols("id template_id procedure_id applied_on applied_by components_copied"),
        ),
        ids=("--procedure",),
    )
    for_value = cc.add_table_leaf(
        group,
        "for-value",
        "approved templates covering a value",
        lambda store, args: template_use.find_template_for(
            store, parameter=args.parameter, unit=args.unit, value=args.value
        ),
        cc.cols("id code parameter unit range_low range_high coverage_factor"),
    )
    cc.add_flags(for_value, ("--parameter", "--unit", "--value"))
    cc.add_table_leaf(
        group,
        "coverage",
        "approved template range coverage",
        lambda store, args: template_use.template_coverage(store),
        cc.cols("parameter unit approved_templates lowest_range_low highest_range_high"),
    )
