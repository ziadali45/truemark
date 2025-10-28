"""Budget template CLI commands."""

import argparse
from typing import Any

from truemark import budget_template_use as template_use
from truemark import cli_common as cc
from truemark.budget_template_apply import approve_template, evaluate_template, retire_template
from truemark.budget_template_components import add_template_component, template_components
from truemark.budget_templates import create_template, get_template, list_templates
from truemark.store import Store
from truemark.uncertainty_crosscheck import (
    cross_check_summary,
    latest_cross_checks,
    run_cross_check,
)

_CREATE = "actor code parameter unit range_low range_high coverage_factor~2 note"
_create = cc.producer(create_template, _CREATE)
_COMPONENT = "actor template_id:id name kind distribution estimate sensitivity~1 source"
_add_component = cc.producer(add_template_component, _COMPONENT + " degrees_of_freedom")
_apply = cc.producer(
    template_use.apply_template, "actor template_id:id procedure_id:procedure on replace"
)


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    group = cc.add_group(subparsers, "budget-template", "uncertainty budget templates")
    opts: dict[str, Any] = {"actor": True}
    opts["flags"] = ("--code", "--parameter", "--unit", "--range-low", "--range-high")
    opts["optional_flags"] = ("--coverage-factor", "--note")
    parsers = cc.register_leaves(group, [cc.leaf("create", "draft a template", _create, **opts)])
    listing = lambda store, args: list_templates(  # noqa: E731
        store, status=args.status, parameter=args.parameter, **cc.page_kwargs(args)
    )
    cols = "id code parameter unit range_low range_high status approved_by"
    opts = {"paged": True, "optional_flags": ("--status", "--parameter")}
    tables = [cc.table("list", "list budget templates", listing, cols, **opts)]
    applications = lambda store, args: template_use.template_applications(  # noqa: E731
        store, procedure_id=args.procedure
    )
    cols = "id template_id procedure_id applied_on applied_by components_copied"
    tables.append(
        cc.table("applications", "template applications", applications, cols, ids=("--procedure",))
    )
    for_value = lambda store, args: template_use.find_template_for(  # noqa: E731
        store, parameter=args.parameter, unit=args.unit, value=args.value
    )
    cols = "id code parameter unit range_low range_high coverage_factor"
    flags = ("--parameter", "--unit", "--value")
    tables.append(cc.table("for-value", "templates covering a value", for_value, cols, flags=flags))
    coverage = lambda store, args: template_use.template_coverage(store)  # noqa: E731
    cols = "parameter unit approved_templates lowest_range_low highest_range_high"
    tables.append(cc.table("coverage", "approved range coverage", coverage, cols))
    cc.register_tables(group, tables)
    cc.add_show_leaf(group, "show one budget template", get_template)
    opts = {"actor": True, "flags": ("--name", "--kind", "--distribution", "--estimate")}
    opts["optional_flags"] = ("--sensitivity", "--source")
    leaves = [cc.leaf("add-component", "add a component", _add_component, **opts)]
    approve = lambda store, args: approve_template(  # noqa: E731
        store, actor=args.actor, template_id=args.id, on=args.on
    )
    leaves.append(cc.leaf("approve", "approve a draft template", approve, actor=True, on=True))
    retire = lambda store, args: retire_template(store, actor=args.actor, template_id=args.id)  # noqa: E731
    leaves.append(cc.leaf("retire", "retire an approved template", retire, actor=True))
    evaluate = lambda store, args: evaluate_template(store, args.id)  # noqa: E731
    leaves.append(cc.leaf("evaluate", "combined and expanded uncertainty", evaluate))
    leaves.append(cc.leaf("apply", "copy into a procedure budget", _apply, actor=True, on=True))
    parsers = cc.register_leaves(group, leaves, id_scoped=True)
    parsers["add-component"].add_argument("--degrees-of-freedom", type=int)
    parsers["apply"].add_argument("--procedure", type=int, required=True)
    parsers["apply"].add_argument("--replace", action="store_true", help="overwrite components")
    components = lambda store, args: template_components(store, args.id)  # noqa: E731
    cols = "id name kind distribution estimate sensitivity degrees_of_freedom source"
    cc.register_tables(
        group, [cc.table("components", "components", components, cols)], id_scoped=True
    )

    def cross_check(store: Store, args: argparse.Namespace) -> object:
        return run_cross_check(
            store,
            actor=args.actor,
            template_id=args.id,
            run_on=args.on,
            trials=args.trials,
            seed=args.seed,
            tolerance_pct=args.tolerance_pct,
        )

    parser = cc.add_id_leaf(
        group,
        "cross-check",
        "Monte Carlo cross-check of the analytic budget",
        cc.fields_handler(cross_check),
        actor=True,
        on=True,
        optional_flags=("--tolerance-pct",),
    )
    parser.add_argument("--trials", type=int, default=20_000)
    parser.add_argument("--seed", type=int, default=20261225)
    parser.set_defaults(tolerance_pct="2")
    latest = cc.table_handler(
        lambda store, args: latest_cross_checks(store, divergent_only=args.divergent_only),
        cc.cols(
            "template_code template_status run_on trials analytic_combined"
            " monte_carlo_sd divergence_pct tolerance_pct divergent"
        ),
    )
    parser = cc.add_leaf(group, "cross-checks", "latest cross-check per template", latest)
    parser.add_argument("--divergent-only", action="store_true")
    totals = cc.fields_handler(lambda store, args: cross_check_summary(store))
    cc.add_leaf(group, "cross-check-summary", "cross-check run totals", totals)
