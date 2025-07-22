"""Segregation-of-duties policy switch.

Role enforcement itself lives with the actor registry in
``truemark.actors``; this module owns only the lab-wide setting
that decides whether certificate issue must differ from the
technician who did the work.
"""

from truemark.actors import registry_active, require_role
from truemark.records import audit_change
from truemark.store import Store

SEGREGATION_KEY = "segregation_of_duties"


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
