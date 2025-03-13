"""Procedure template CLI commands, including uncertainty budgets."""

import argparse
from decimal import Decimal

from truemark import budgets, capacity, procedure_revisions
from truemark import cli_common as cc
from truemark.environment_limits import set_limits
from truemark.money import parse_cents
from truemark.procedures import (
    add_procedure_point,
    create_procedure,
    get_procedure,
    list_procedure_points,
    list_procedures,
    set_procedure_active,
    set_procedure_price,
)
from truemark.store import Store
from truemark.validation import parse_decimal


def _create(store: Store, args: argparse.Namespace) -> object:
    return create_procedure(
        store,
        actor=args.actor,
        code=args.code,
        name=args.name,
        instrument_type=args.type,
        required_competency=args.required_level,
        price_cents=parse_cents("price", args.price) if args.price else 0,
    )


def _show(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    procedure = get_procedure(store, args.id)
    payload = {"procedure": procedure, "points": list_procedure_points(store, args.id)}
    return payload, cc.fields_outcome(procedure)[1]


def _component_payload(stored: budgets.StoredComponent) -> dict[str, object]:
    component = stored.component
    return {
        "id": stored.id,
        "procedure_id": stored.procedure_id,
        "name": component.name,
        "kind": component.kind,
        "distribution": component.distribution,
        "estimate": component.estimate,
        "sensitivity": component.sensitivity,
        "standard_uncertainty": component.standard_uncertainty,
        "contribution": component.contribution,
        "degrees_of_freedom": component.degrees_of_freedom,
        "source": stored.source,
    }


def _add_component(store: Store, args: argparse.Namespace) -> dict[str, object]:
    stored = budgets.add_component(
        store,
        actor=args.actor,
        procedure_id=args.procedure,
        name=args.name,
        kind=budgets.parse_kind(args.kind),
        distribution=budgets.parse_distribution(args.distribution),
        estimate=args.estimate,
        sensitivity=args.sensitivity,
        degrees_of_freedom=args.degrees_of_freedom,
        source=args.source,
    )
    return _component_payload(stored)


def _budget(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    factor = parse_decimal("coverage_factor", args.coverage_factor)
    budget = budgets.procedure_budget(store, args.procedure, coverage_factor=factor)
    result = budget.result
    payload = {
        "procedure_id": budget.procedure_id,
        "procedure_code": budget.procedure_code,
        "unit": budget.unit,
        "combined_standard_uncertainty": result.combined,
        "coverage_factor": result.coverage_factor,
        "expanded_uncertainty": result.expanded,
        "expanded_uncertainty_reported": result.expanded_reported,
        "effective_degrees_of_freedom": result.effective_degrees_of_freedom,
        "components": [
            {
                "name": component.name,
                "contribution": component.contribution,
                "variance_share_percent": result.variance_share(component) * Decimal(100),
            }
            for component in result.components
        ],
    }
    text = (
        f"procedure {budget.procedure_code}: u_c={result.combined} {budget.unit}, "
        f"U={result.expanded_reported} {budget.unit} (k={result.coverage_factor})"
    )
    return payload, text


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    group = cc.add_group(subparsers, "procedure", "calibration procedure templates")
    parser = cc.add_leaf(
        group, "create", "create a procedure template", cc.fields_handler(_create), actor=True
    )
    cc.add_flags(parser, ("--code", "--name"))
    parser.add_argument("--type", required=True, help="instrument type, e.g. caliper")
    parser.add_argument("--required-level", type=int, required=True, help="competency 1-5")
    parser.add_argument("--price", help="list price USD amount, e.g. 125.00")
    listing = cc.table_handler(
        lambda store, args: list_procedures(
            store, instrument_type=args.type, active_only=args.active_only, **cc.page_kwargs(args)
        ),
        ["id", "code", "name", "instrument_type", "required_competency", "price_cents", "active"],
    )
    parser = cc.add_list_leaf(group, "list procedure templates", listing)
    parser.add_argument("--type", help="only this instrument type")
    cc.add_active_only(parser)
    cc.add_id_leaf(group, "show", "show a procedure and its points", _show)
    deactivate = cc.fields_handler(
        lambda store, args: set_procedure_active(
            store, actor=args.actor, procedure_id=args.id, active=False
        )
    )
    cc.add_id_leaf(group, "deactivate", "deactivate a procedure", deactivate, actor=True)
    price = cc.fields_handler(
        lambda store, args: set_procedure_price(
            store,
            actor=args.actor,
            procedure_id=args.id,
            price_cents=parse_cents("price", args.price),
        )
    )
    parser = cc.add_id_leaf(group, "price", "set the procedure list price", price, actor=True)
    parser.add_argument("--price", required=True, help="USD amount, e.g. 125.00")
    estimate = cc.fields_handler(
        lambda store, args: capacity.set_estimated_minutes(
            store, actor=args.actor, procedure_id=args.id, estimated_minutes=args.minutes
        )
    )
    parser = cc.add_id_leaf(group, "estimate", "set estimated duration", estimate, actor=True)
    parser.add_argument("--minutes", type=int, required=True)
    add_point = cc.fields_handler(
        lambda store, args: add_procedure_point(
            store,
            actor=args.actor,
            procedure_id=args.procedure,
            sort_order=args.sort_order,
            **cc.point_kwargs(args),
        )
    )
    parser = cc.add_leaf(group, "add-point", "add a template point", add_point, actor=True)
    cc.add_procedure_arg(parser)
    cc.add_point_arguments(parser)
    parser.add_argument("--sort-order", type=int, default=0)
    points = cc.table_handler(
        lambda store, args: list_procedure_points(store, args.procedure),
        ["id", "label", "nominal", "unit", "tolerance_plus", "tolerance_minus", "uncertainty"],
    )
    parser = cc.add_leaf(group, "points", "list template points", points)
    cc.add_procedure_arg(parser)
    parser = cc.add_leaf(
        group,
        "add-component",
        "add an uncertainty budget component",
        cc.fields_handler(_add_component),
        actor=True,
    )
    cc.add_procedure_arg(parser)
    parser.add_argument("--name", required=True)
    parser.add_argument("--kind", required=True, help="type_a or type_b")
    parser.add_argument(
        "--distribution", required=True, help="normal, rectangular, triangular or u_shaped"
    )
    parser.add_argument("--estimate", required=True, help="half-width or standard deviation")
    parser.add_argument("--sensitivity", default="1")
    parser.add_argument("--degrees-of-freedom", type=int)
    parser.add_argument("--source", help="where the estimate came from")
    components = cc.table_handler(
        lambda store, args: [
            _component_payload(item) for item in budgets.list_components(store, args.procedure)
        ],
        ["id", "name", "kind", "distribution", "estimate", "standard_uncertainty", "contribution"],
    )
    parser = cc.add_leaf(group, "components", "list uncertainty budget components", components)
    cc.add_procedure_arg(parser)
    remove = cc.fields_handler(
        lambda store, args: _component_payload(
            budgets.remove_component(store, actor=args.actor, component_id=args.id)
        )
    )
    cc.add_id_leaf(group, "remove-component", "remove an uncertainty component", remove, actor=True)
    parser = cc.add_leaf(group, "budget", "compute the uncertainty budget", _budget)
    cc.add_procedure_arg(parser)
    parser.add_argument("--coverage-factor", default="2", help="k, default 2")
    env_limits = cc.fields_handler(
        lambda store, args: set_limits(
            store,
            actor=args.actor,
            procedure_id=args.id,
            temp_min_c=args.temp_min,
            temp_max_c=args.temp_max,
            humidity_min_pct=args.humidity_min,
            humidity_max_pct=args.humidity_max,
            policy=args.policy,
        )
    )
    parser = cc.add_id_leaf(
        group, "env-limits", "set environmental limits and policy", env_limits, actor=True
    )
    parser.add_argument("--temp-min", help="minimum temperature Celsius")
    parser.add_argument("--temp-max", help="maximum temperature Celsius")
    parser.add_argument("--humidity-min", help="minimum humidity percent")
    parser.add_argument("--humidity-max", help="maximum humidity percent")
    parser.add_argument("--policy", default="warn", help="off, warn or block")
    draft = cc.fields_handler(
        lambda store, args: procedure_revisions.draft_revision(
            store, actor=args.actor, procedure_id=args.id, summary=args.summary
        )
    )
    parser = cc.add_id_leaf(group, "revise", "draft a procedure revision", draft, actor=True)
    parser.add_argument("--summary", required=True)
    approve = cc.fields_handler(
        lambda store, args: procedure_revisions.approve_revision(
            store, actor=args.actor, revision_id=args.id, effective_on=args.on
        )
    )
    parser = cc.add_id_leaf(
        group, "approve-revision", "approve a draft revision", approve, actor=True
    )
    cc.add_on(parser)
    revisions = cc.table_handler(
        lambda store, args: procedure_revisions.list_revisions(store, args.id),
        ["id", "revision_no", "summary", "effective_on", "approved_by", "status"],
    )
    cc.add_id_leaf(group, "revisions", "list procedure revisions", revisions)
