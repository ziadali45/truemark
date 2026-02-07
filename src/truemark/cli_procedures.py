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
    parser = cc.add_leaf(
        group,
        "add-component",
        "add an uncertainty budget component",
        cc.fields_handler(_add_component),
        actor=True,
        procedure=True,
        flags=("--name", "--kind", "--distribution", "--estimate"),
        optional_flags=("--sensitivity", "--source"),
    )
    parser.add_argument("--degrees-of-freedom", type=int)
    components = cc.table_handler(
        lambda store, args: [
            _component_payload(item) for item in budgets.list_components(store, args.procedure)
        ],
        cc.cols("id name kind distribution estimate standard_uncertainty contribution"),
    )
    cc.add_leaf(
        group, "components", "list uncertainty budget components", components, procedure=True
    )
    remove = cc.fields_handler(
        lambda store, args: _component_payload(
            budgets.remove_component(store, actor=args.actor, component_id=args.id)
        )
    )
    cc.add_id_leaf(group, "remove-component", "remove an uncertainty component", remove, actor=True)
    parser = cc.add_leaf(group, "budget", "compute the uncertainty budget", _budget, procedure=True)
    parser.add_argument("--coverage-factor", default="2", help="k, default 2")
    guard_cols = "alpha label z_value combined_uncertainty expanded_uncertainty guard_width unit"
    guard = cc.table_handler(
        lambda store, args: budget_guard_bands(
            store,
            args.procedure,
            alphas=parse_alpha_choice(args.alpha),
            coverage_factor=parse_decimal("coverage_factor", args.coverage_factor),
        ),
        cc.cols(guard_cols),
    )
    parser = cc.add_leaf(
        group, "guard-bands", "guard widths per alpha level", guard, procedure=True
    )
    parser.add_argument("--alpha", help="one alpha level, e.g. 0.05 or 5% (default: all)")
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
            policy=args.policy or "warn",
        )
    )
    cc.add_id_leaf(
        group,
        "env-limits",
        "set environmental limits and policy",
        env_limits,
        actor=True,
        optional_flags=("--temp-min", "--temp-max", "--humidity-min", "--humidity-max", "--policy"),
    )
    draft = cc.fields_handler(
        lambda store, args: procedure_revisions.draft_revision(
            store, actor=args.actor, procedure_id=args.id, summary=args.summary
        )
    )
    cc.add_id_leaf(
        group, "revise", "draft a procedure revision", draft, actor=True, flags=("--summary",)
    )
    approve = cc.fields_handler(
        lambda store, args: procedure_revisions.approve_revision(
            store, actor=args.actor, revision_id=args.id, effective_on=args.on
        )
    )
    cc.add_id_leaf(
        group, "approve-revision", "approve a draft revision", approve, actor=True, on=True
    )
    cc.add_id_table_leaf(
        group,
        "revisions",
        "list procedure revisions",
        lambda store, args: procedure_revisions.list_revisions(store, args.id),
        cc.cols("id revision_no summary effective_on approved_by status"),
    )
