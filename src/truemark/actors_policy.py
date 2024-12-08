"""Actor enforcement: registration, roles and segregation of duties."""

from truemark.actors import Actor, find_actor, registry_active
from truemark.errors import BlockedError
from truemark.records import audit_change
from truemark.store import Store

SEGREGATION_KEY = "segregation_of_duties"


def require_registered(store: Store, code: str) -> Actor:
    """The active registered actor for a mutation, or a refusal."""
    actor = find_actor(store, code)
    if actor is None:
        raise BlockedError(f"actor {code!r} is not registered")
    if not actor.active:
        raise BlockedError(f"actor {code!r} is inactive")
    return actor


def require_role(store: Store, code: str, roles: tuple[str, ...], action: str) -> Actor:
    actor = require_registered(store, code)
    if actor.role not in roles:
        raise BlockedError(
            f"actor {code!r} with role {actor.role} cannot {action}; "
            f"needs one of: {', '.join(roles)}"
        )
    return actor


def check_mutation_actor(store: Store, code: str) -> None:
    """Refuse unregistered mutation actors once the registry is in use."""
    if registry_active(store):
        require_registered(store, code)


def segregation_enabled(store: Store) -> bool:
    row = store.query_one("SELECT value FROM lab_settings WHERE key = ?", (SEGREGATION_KEY,))
    return bool(row and str(row["value"]) == "on")


def set_segregation(store: Store, *, actor: str, enabled: bool) -> bool:
    with store.mutation(actor) as actor:
        if registry_active(store):
            require_role(store, actor, ("admin",), "change segregation of duties")
        store.execute(
            "INSERT INTO lab_settings (key, value) VALUES (?, ?)"
            " ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (SEGREGATION_KEY, "on" if enabled else "off"),
        )
        audit_change(
            store, actor, "settings.segregation", "settings", 0, "on" if enabled else "off"
        )
    return segregation_enabled(store)
