"""Actor registry CLI commands."""

import argparse

from truemark import cli_common as cc
from truemark.actors import get_actor, list_actors, register_actor, set_actor_active
from truemark.actors_policy import segregation_enabled, set_segregation
from truemark.store import Store


def _segregation(store: Store, args: argparse.Namespace) -> dict[str, object]:
    if args.state is None:
        return {"segregation_of_duties": segregation_enabled(store)}
    enabled = set_segregation(store, actor=args.actor, enabled=args.state == "on")
    return {"segregation_of_duties": enabled}


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    group = cc.add_group(subparsers, "actor", "registered actors and roles")
    create = cc.fields_handler(
        lambda store, args: register_actor(
            store, actor=args.actor, code=args.code, name=args.name, role=args.role
        )
    )
    parser = cc.add_leaf(group, "register", "register an actor", create, actor=True)
    parser.add_argument("--code", required=True)
    parser.add_argument("--name", required=True)
    parser.add_argument("--role", required=True, help="admin, technician, reviewer or auditor")
    listing = cc.table_handler(
        lambda store, args: list_actors(
            store, active_only=args.active_only, **cc.page_kwargs(args)
        ),
        ["id", "code", "name", "role", "active"],
    )
    parser = cc.add_list_leaf(group, "list registered actors", listing)
    parser.add_argument("--active-only", action="store_true")
    show = cc.fields_handler(lambda store, args: get_actor(store, args.id))
    cc.add_id_leaf(group, "show", "show one actor", show)
    deactivate = cc.fields_handler(
        lambda store, args: set_actor_active(
            store, actor=args.actor, actor_id=args.id, active=False
        )
    )
    cc.add_id_leaf(group, "deactivate", "deactivate an actor", deactivate, actor=True)
    activate = cc.fields_handler(
        lambda store, args: set_actor_active(store, actor=args.actor, actor_id=args.id, active=True)
    )
    cc.add_id_leaf(group, "activate", "reactivate an actor", activate, actor=True)
    parser = cc.add_leaf(
        group,
        "segregation",
        "show or set segregation of duties",
        cc.fields_handler(_segregation),
        actor=True,
    )
    parser.add_argument("--state", choices=("on", "off"), help="omit to show current state")
