"""Procedure template CLI commands, including uncertainty budgets.

A procedure states its points, price, estimated duration,
environmental limits and uncertainty components; revisions are
drafted and approved here so a template change is never silent.
Environmental limits stated here are what the environment alarm
rules and completion policies are judged against in practice.
"""

import argparse
from decimal import Decimal

from truemark import budgets, capacity, procedure_revisions
from truemark import cli_common as cc
from truemark.budget_guard_bands import budget_guard_bands
from truemark.environment_limits import set_limits
from truemark.guard_band_advice import parse_alpha_choice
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
    who = args.actor
    return create_procedure(
        store,
        actor=who,
        code=args.code,
        name=args.name,
        instrument_type=args.type,
        required_competency=args.required_level,
        price_cents=parse_cents("price", args.price) if args.price else 0,
    )


def _show(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    """Procedure fields as text, procedure plus points as JSON.

    The points ride along in the payload because a template without
    its measurement points is not enough to judge whether it fits
    the instrument on the bench.
    """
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
        sensitivity=args.sensitivity or "1",
        degrees_of_freedom=args.degrees_of_freedom,
        source=args.source,
    )
    return _component_payload(stored)


def _budget(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    """Combined and expanded uncertainty with per-component shares.

    Text output is the one-line summary an operator quotes; JSON
    carries every component's variance share for budget review.
    """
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
    tables = cc.register_tables(
        group,
        [
            cc.table(
                "list",
                "list procedure templates",
                lambda store, args: list_procedures(
                    store,
                    instrument_type=args.type,
                    active_only=args.active_only,
                    **cc.page_kwargs(args),
                ),
                "id code name instrument_type required_competency price_cents active",
                paged=True,
                active_only=True,
            ),
            cc.table(
                "points",
                "list template points",
                lambda store, args: list_procedure_points(store, args.procedure),
                "id label nominal unit tolerance_plus tolerance_minus uncertainty",
                procedure=True,
            ),
        ],
    )
    tables["list"].add_argument("--type", help="only this instrument type")
    cc.add_id_leaf(group, "show", "show a procedure and its points", _show)
    leaves = cc.register_leaves(
        group,
        [
            cc.leaf(
                "create",
                "create a procedure template",
                _create,
                actor=True,
                flags=("--code", "--name", "--type"),
                optional_flags=("--price",),
            ),
            cc.leaf(
                "deactivate",
                "deactivate a procedure",
                lambda store, args: set_procedure_active(
                    store, actor=args.actor, procedure_id=args.id, active=False
                ),
                actor=True,
                id_scoped=True,
            ),
            cc.leaf(
                "price",
                "set the procedure list price",
                lambda store, args: set_procedure_price(
                    store,
                    actor=args.actor,
                    procedure_id=args.id,
                    price_cents=parse_cents("price", args.price),
                ),
                actor=True,
                id_scoped=True,
                flags=("--price",),
            ),
            cc.leaf(
                "estimate",
                "set estimated duration",
                cc.producer(
                    capacity.set_estimated_minutes,
                    "actor procedure_id:id estimated_minutes:minutes",
                ),
                actor=True,
                id_scoped=True,
            ),
            cc.leaf(
                "add-point",
                "add a template point",
                lambda store, args: add_procedure_point(
                    store,
                    actor=args.actor,
                    procedure_id=args.procedure,
                    sort_order=args.sort_order,
                    parameter=args.parameter or "",
                    **cc.point_kwargs(args),
                ),
                actor=True,
                procedure=True,
            ),
        ],
    )
    leaves["create"].add_argument(
        "--required-level", type=int, required=True, help="competency 1-5"
    )
    leaves["estimate"].add_argument("--minutes", type=int, required=True)
    cc.add_point_arguments(leaves["add-point"])
    leaves["add-point"].add_argument("--sort-order", type=int, default=0)
    leaves["add-point"].add_argument("--parameter", help="entry-rule parameter for readings")
    _register_budget(group)


def _register_budget(group: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    """Uncertainty budget, env-limit and revision leaves as specs."""
    tables = cc.register_tables(
        group,
        [
            cc.table(
                "components",
                "list uncertainty budget components",
                lambda store, args: [
                    _component_payload(item)
                    for item in budgets.list_components(store, args.procedure)
                ],
                "id name kind distribution estimate standard_uncertainty contribution",
                procedure=True,
            ),
            cc.table(
                "guard-bands",
                "guard widths per alpha level",
                lambda store, args: budget_guard_bands(
                    store,
                    args.procedure,
                    alphas=parse_alpha_choice(args.alpha),
                    coverage_factor=parse_decimal("coverage_factor", args.coverage_factor),
                ),
                "alpha label z_value combined_uncertainty expanded_uncertainty guard_width unit",
                procedure=True,
            ),
            cc.table(
                "revisions",
                "list procedure revisions",
                lambda store, args: procedure_revisions.list_revisions(store, args.id),
                "id revision_no summary effective_on approved_by status",
                id_scoped=True,
            ),
        ],
    )
    tables["guard-bands"].add_argument(
        "--alpha", help="one alpha level, e.g. 0.05 or 5% (default: all)"
    )
    tables["guard-bands"].add_argument("--coverage-factor", default="2", help="k, default 2")
    parser = cc.add_leaf(group, "budget", "compute the uncertainty budget", _budget, procedure=True)
    parser.add_argument("--coverage-factor", default="2", help="k, default 2")
    leaves = cc.register_leaves(
        group,
        [
            cc.leaf(
                "add-component",
                "add an uncertainty budget component",
                _add_component,
                actor=True,
                procedure=True,
                flags=("--name", "--kind", "--distribution", "--estimate"),
                optional_flags=("--sensitivity", "--source"),
            ),
            cc.leaf(
                "remove-component",
                "remove an uncertainty component",
                lambda store, args: _component_payload(
                    budgets.remove_component(store, actor=args.actor, component_id=args.id)
                ),
                actor=True,
                id_scoped=True,
            ),
            cc.leaf(
                "env-limits",
                "set environmental limits and policy",
                lambda store, args: set_limits(
                    store,
                    actor=args.actor,
                    procedure_id=args.id,
                    temp_min_c=args.temp_min,
                    temp_max_c=args.temp_max,
                    humidity_min_pct=args.humidity_min,
                    humidity_max_pct=args.humidity_max,
                    policy=args.policy or "warn",
                ),
                actor=True,
                id_scoped=True,
                optional_flags=(
                    "--temp-min",
                    "--temp-max",
                    "--humidity-min",
                    "--humidity-max",
                    "--policy",
                ),
            ),
            cc.leaf(
                "revise",
                "draft a procedure revision",
                cc.producer(procedure_revisions.draft_revision, "actor procedure_id:id summary"),
                actor=True,
                id_scoped=True,
                flags=("--summary",),
            ),
            cc.leaf(
                "approve-revision",
                "approve a draft revision",
                cc.producer(
                    procedure_revisions.approve_revision, "actor revision_id:id effective_on:on"
                ),
                actor=True,
                on=True,
                id_scoped=True,
            ),
        ],
    )
    leaves["add-component"].add_argument("--degrees-of-freedom", type=int)
