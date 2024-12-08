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

from truemark.errors import ConflictError, ValidationError
from truemark.records import (
    audit_created,
    ensure_unique_code,
    flip_active,
    get_by_code,
    get_record,
    list_records,
)
from truemark.store import Store
from truemark.validation import page_clause, require_code, require_text

ROLES = ("admin", "technician", "reviewer", "auditor")
_COLUMNS = "id, code, name, role, active"


class Actor(NamedTuple):
    id: int
    code: str
    name: str
    role: str
    active: bool = True


def parse_role(value: str) -> str:
    cleaned = value.strip().lower()
    if cleaned not in ROLES:
        raise ValidationError(f"role must be one of: {', '.join(ROLES)}; got {value!r}")
    return cleaned


def registry_active(store: Store) -> bool:
    row = store.query_one("SELECT COUNT(*) AS total FROM actors")
    return bool(row and int(row["total"]) > 0)


def find_actor(store: Store, code: str) -> Actor | None:
    rows = list_records(
        store, Actor, f"SELECT {_COLUMNS} FROM actors WHERE code = ?", (code.strip(),)
    )
    return rows[0] if rows else None


def register_actor(store: Store, *, actor: str, code: str, name: str, role: str) -> Actor:
    from truemark.actors_policy import require_role

    code = require_code("code", code)
    name = require_text("name", name, max_length=200)
    role = parse_role(role)
    with store.mutation(actor) as actor:
        if registry_active(store):
            require_role(store, actor, ("admin",), "administer actors")
        elif role != "admin":
            raise ValidationError("the first registered actor must be an admin")
        ensure_unique_code(store, "actors", code, "actor")
        actor_id = store.insert(
            "INSERT INTO actors (code, name, role) VALUES (?, ?, ?)", (code, name, role)
        )
        audit_created(store, actor=actor, entity_type="actor", entity_id=actor_id, code=code)
    return get_actor(store, actor_id)


def get_actor(store: Store, actor_id: int) -> Actor:
    return get_record(store, Actor, "actors", _COLUMNS, actor_id, "actor")


def get_actor_by_code(store: Store, code: str) -> Actor:
    return get_by_code(store, Actor, "actors", _COLUMNS, code, "actor")


def list_actors(
    store: Store, *, active_only: bool = False, limit: int | None = None, offset: int = 0
) -> list[Actor]:
    clause, page_params = page_clause(limit, offset)
    where = "WHERE active = 1 " if active_only else ""
    return list_records(
        store, Actor, f"SELECT {_COLUMNS} FROM actors {where}ORDER BY code{clause}", page_params
    )


def set_actor_active(store: Store, *, actor: str, actor_id: int, active: bool) -> Actor:
    from truemark.actors_policy import require_role

    with store.mutation(actor) as actor:
        require_role(store, actor, ("admin",), "administer actors")
        target = get_actor(store, actor_id)
        if not active and target.role == "admin":
            admins = [a for a in list_actors(store, active_only=True) if a.role == "admin"]
            if len(admins) <= 1:
                raise ConflictError("cannot deactivate the last active admin")
        flip_active(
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
