"""Registered actors and roles.

The registry is opt-in: while it is empty, any named actor may mutate
(the legacy single-operator mode). Registering the first actor — who
must be an admin — turns enforcement on (see actors_policy): from
then on every mutation must come from a registered, active actor and
actor administration needs an admin.

Actor codes are the identity mutations carry (``--actor alice``), so a
technician whose code is ``alice`` and an actor ``alice`` are the same
person for segregation purposes. This is an accountability control,
not authentication: whoever can write the database file can bypass
it, and the docs say so.
"""

from typing import NamedTuple

from truemark import records
from truemark.errors import BlockedError, ConflictError, ValidationError
from truemark.store import Store, register_actor_check
from truemark.validation import require_choice, require_code, require_text

ROLES = ("admin", "technician", "reviewer", "auditor")
_COLUMNS = "id, code, name, role, active"


class Actor(NamedTuple):
    id: int
    code: str
    name: str
    role: str
    active: bool = True


def parse_role(value: str) -> str:
    return require_choice("role", value.strip().lower(), ROLES)


def registry_active(store: Store) -> bool:
    row = store.query_one("SELECT COUNT(*) AS total FROM actors")
    return bool(row and int(row["total"]) > 0)


def find_actor(store: Store, code: str) -> Actor | None:
    rows = records.list_records(
        store, Actor, f"SELECT {_COLUMNS} FROM actors WHERE code = ?", (code.strip(),)
    )
    return rows[0] if rows else None


def require_registered(store: Store, code: str) -> Actor:
    """The active registered actor for a mutation, or a refusal."""
    actor = find_actor(store, code)
    if actor is None:
        raise BlockedError(f"actor {code!r} is not registered")
    if not actor.active:
        raise BlockedError(f"actor {code!r} is inactive")
    return actor


def check_mutation_actor(store: Store, code: str) -> None:
    """The registry check behind ``Store.mutation``'s callback.

    An empty registry is the legacy single-operator mode; once any
    actor is registered, mutations need a registered, active actor.
    Registered with the store at import (below) so the persistence
    layer carries no actor-table query of its own.
    """
    if registry_active(store):
        require_registered(store, code)


register_actor_check(check_mutation_actor)


def require_role(store: Store, code: str, roles: tuple[str, ...], action: str) -> Actor:
    actor = require_registered(store, code)
    if actor.role not in roles:
        raise BlockedError(
            f"actor {code!r} with role {actor.role} cannot {action}; "
            f"needs one of: {', '.join(roles)}"
        )
    return actor


def register_actor(store: Store, *, actor: str, code: str, name: str, role: str) -> Actor:
    code = require_code("code", code)
    name = require_text("name", name, max_length=200)
    role = parse_role(role)
    with store.mutation(actor) as actor:
        if registry_active(store):
            require_role(store, actor, ("admin",), "administer actors")
        elif role != "admin":
            raise ValidationError("the first registered actor must be an admin")
        actor_id = records.create_coded(
            store, actor, "actors", "actor", "actor", code, {"name": name, "role": role}
        )
    return get_actor(store, actor_id)


def get_actor(store: Store, actor_id: int) -> Actor:
    return records.get_record(store, Actor, "actors", _COLUMNS, actor_id, "actor")


def get_actor_by_code(store: Store, code: str) -> Actor:
    return records.get_by_code(store, Actor, "actors", _COLUMNS, code, "actor")


def list_actors(
    store: Store, *, active_only: bool = False, limit: int | None = None, offset: int = 0
) -> list[Actor]:
    return records.list_filtered(
        store,
        Actor,
        "actors",
        _COLUMNS,
        [("active", 1 if active_only else None)],
        "code",
        (limit, offset),
    )


def set_actor_active(store: Store, *, actor: str, actor_id: int, active: bool) -> Actor:
    with store.mutation(actor) as actor:
        require_role(store, actor, ("admin",), "administer actors")
        target = get_actor(store, actor_id)
        if not active and target.role == "admin":
            admins = [a for a in list_actors(store, active_only=True) if a.role == "admin"]
            if len(admins) <= 1:
                raise ConflictError("cannot deactivate the last active admin")
        records.flip_active(
            store,
            actor=actor,
            table="actors",
            entity_type="actor",
            entity_id=actor_id,
            code=target.code,
            current=target.active,
            active=active,
            action="actor.activate" if active else "actor.deactivate",
        )
    return get_actor(store, actor_id)
