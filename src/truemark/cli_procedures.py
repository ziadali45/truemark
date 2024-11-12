"""Procedure template CLI commands, including uncertainty budgets."""

import argparse
from decimal import Decimal

from truemark import budgets
from truemark.cli_common import (
    add_group,
    add_id_leaf,
    add_leaf,
    add_list_leaf,
    add_point_arguments,
    fields_outcome,
    page_kwargs,
    point_kwargs,
    table_outcome,
)
from truemark.procedures import (
    add_procedure_point,
    create_procedure,
    get_procedure,
    list_procedure_points,
    list_procedures,
    set_procedure_active,
)
from truemark.store import Store
from truemark.validation import parse_decimal


def _create(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    return fields_outcome(
        create_procedure(
            store,
            actor=args.actor,
            code=args.code,
            name=args.name,
            instrument_type=args.type,
            required_competency=args.required_level,
        )
    )


def _list(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    return table_outcome(
        list_procedures(
            store, instrument_type=args.type, active_only=args.active_only, **page_kwargs(args)
        ),
        ["id", "code", "name", "instrument_type", "required_competency", "active"],
    )


def _show(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    procedure = get_procedure(store, args.id)
    payload = {
        "procedure": procedure,
        "points": list_procedure_points(store, args.id),
    }
    return payload, fields_outcome(procedure)[1]


def _deactivate(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    return fields_outcome(
        set_procedure_active(store, actor=args.actor, procedure_id=args.id, active=False)
    )


def _add_point(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    return fields_outcome(
        add_procedure_point(
            store,
            actor=args.actor,
            procedure_id=args.procedure,
            sort_order=args.sort_order,
            **point_kwargs(args),
        )
    )


def _points(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    return table_outcome(
        list_procedure_points(store, args.procedure),
        ["id", "label", "nominal", "unit", "tolerance_plus", "tolerance_minus", "uncertainty"],
    )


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


def _add_component(store: Store, args: argparse.Namespace) -> tuple[object, str]:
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
    return fields_outcome(_component_payload(stored))


def _components(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    items = budgets.list_components(store, args.procedure)
    payload = [_component_payload(item) for item in items]
    return table_outcome(
        payload,
        ["id", "name", "kind", "distribution", "estimate", "standard_uncertainty", "contribution"],
    )


def _remove_component(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    return fields_outcome(
        _component_payload(budgets.remove_component(store, actor=args.actor, component_id=args.id))
    )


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
    group = add_group(subparsers, "procedure", "calibration procedure templates")
    parser = add_leaf(group, "create", "create a procedure template", _create, actor=True)
    parser.add_argument("--code", required=True)
    parser.add_argument("--name", required=True)
    parser.add_argument("--type", required=True, help="instrument type, e.g. caliper")
    parser.add_argument("--required-level", type=int, required=True, help="competency 1-5")
    parser = add_list_leaf(group, "list procedure templates", _list)
    parser.add_argument("--type", help="only this instrument type")
    parser.add_argument("--active-only", action="store_true")
    add_id_leaf(group, "show", "show a procedure and its points", _show)
    add_id_leaf(group, "deactivate", "deactivate a procedure", _deactivate, actor=True)
    parser = add_leaf(group, "add-point", "add a template point", _add_point, actor=True)
    parser.add_argument("--procedure", type=int, required=True)
    add_point_arguments(parser)
    parser.add_argument("--sort-order", type=int, default=0)
    parser = add_leaf(group, "points", "list template points", _points)
    parser.add_argument("--procedure", type=int, required=True)
    parser = add_leaf(
        group, "add-component", "add an uncertainty budget component", _add_component, actor=True
    )
    parser.add_argument("--procedure", type=int, required=True)
    parser.add_argument("--name", required=True)
    parser.add_argument("--kind", required=True, help="type_a or type_b")
    parser.add_argument(
        "--distribution", required=True, help="normal, rectangular, triangular or u_shaped"
    )
    parser.add_argument("--estimate", required=True, help="half-width or standard deviation")
    parser.add_argument("--sensitivity", default="1")
    parser.add_argument("--degrees-of-freedom", type=int)
    parser.add_argument("--source", help="where the estimate came from")
    parser = add_leaf(group, "components", "list uncertainty budget components", _components)
    parser.add_argument("--procedure", type=int, required=True)
    add_id_leaf(
        group, "remove-component", "remove an uncertainty component", _remove_component, actor=True
    )
    parser = add_leaf(group, "budget", "compute the uncertainty budget", _budget)
    parser.add_argument("--procedure", type=int, required=True)
    parser.add_argument("--coverage-factor", default="2", help="k, default 2")
