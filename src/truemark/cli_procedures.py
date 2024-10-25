"""Procedure template CLI commands."""

import argparse

from truemark.cli_common import (
    add_group,
    add_id_leaf,
    add_leaf,
    add_pagination,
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


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    group = add_group(subparsers, "procedure", "calibration procedure templates")
    parser = add_leaf(group, "create", "create a procedure template", _create, actor=True)
    parser.add_argument("--code", required=True)
    parser.add_argument("--name", required=True)
    parser.add_argument("--type", required=True, help="instrument type, e.g. caliper")
    parser.add_argument("--required-level", type=int, required=True, help="competency 1-5")
    parser = add_leaf(group, "list", "list procedure templates", _list)
    parser.add_argument("--type", help="only this instrument type")
    parser.add_argument("--active-only", action="store_true")
    add_pagination(parser)
    add_id_leaf(group, "show", "show a procedure and its points", _show)
    add_id_leaf(group, "deactivate", "deactivate a procedure", _deactivate, actor=True)
    parser = add_leaf(group, "add-point", "add a template point", _add_point, actor=True)
    parser.add_argument("--procedure", type=int, required=True)
    add_point_arguments(parser)
    parser.add_argument("--sort-order", type=int, default=0)
    parser = add_leaf(group, "points", "list template points", _points)
    parser.add_argument("--procedure", type=int, required=True)
