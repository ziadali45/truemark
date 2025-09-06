"""Budget template CLI commands."""

import argparse
from typing import Any

from truemark import budget_template_use as template_use
from truemark import cli_common as cc
from truemark.budget_template_apply import approve_template, evaluate_template, retire_template
from truemark.budget_template_components import add_template_component, template_components
from truemark.budget_templates import create_template, get_template, list_templates
from truemark.store import Store

Args = argparse.Namespace


def _create(store: Store, args: Args) -> Any:
    fields: dict[str, Any] = {"actor": args.actor, "code": args.code, "parameter": args.parameter}
    fields.update(unit=args.unit, range_low=args.range_low, range_high=args.range_high)
    fields.update(coverage_factor=args.coverage_factor or "2", note=args.note)
    return create_template(store, **fields)


def _add_component(store: Store, args: Args) -> Any:
    fields: dict[str, Any] = {"actor": args.actor, "template_id": args.id, "name": args.name}
    fields.update(kind=args.kind, distribution=args.distribution, estimate=args.estimate)
    fields.update(sensitivity=args.sensitivity or "1", source=args.source)
    return add_template_component(store, degrees_of_freedom=args.degrees_of_freedom, **fields)


def _apply(store: Store, args: Args) -> Any:
    fields = {"actor": args.actor, "template_id": args.id, "procedure_id": args.procedure}
    return template_use.apply_template(store, on=args.on, replace=args.replace, **fields)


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
