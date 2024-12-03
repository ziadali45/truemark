"""Laboratory technicians and their competency levels (1 junior - 5 lead)."""

from truemark.records import (
    audit_created,
    ensure_unique_code,
    flip_active,
    get_by_code,
    get_record,
    list_records,
)
from truemark.specs import Technician
from truemark.store import Store
from truemark.validation import (
    optional_email,
    page_clause,
    require_code,
    require_positive_int,
    require_text,
)

_COLUMNS = "id, code, name, email, competency_level, active"


def create_technician(
    store: Store,
    *,
    actor: str,
    code: str,
    name: str,
    competency_level: int,
    email: str | None = None,
) -> Technician:
    code = require_code("code", code)
    name = require_text("name", name)
    level = require_positive_int("competency_level", competency_level, maximum=5)
    email = optional_email(email)
    with store.mutation(actor) as actor:
        ensure_unique_code(store, "technicians", code, "technician")
        technician_id = store.insert(
            "INSERT INTO technicians (code, name, email, competency_level) VALUES (?, ?, ?, ?)",
            (code, name, email, level),
        )
        audit_created(
            store, actor=actor, entity_type="technician", entity_id=technician_id, code=code
        )
    return get_technician(store, technician_id)


def get_technician(store: Store, technician_id: int) -> Technician:
    return get_record(store, Technician, "technicians", _COLUMNS, technician_id, "technician")


def get_technician_by_code(store: Store, code: str) -> Technician:
    return get_by_code(store, Technician, "technicians", _COLUMNS, code, "technician")


def list_technicians(
    store: Store, *, active_only: bool = False, limit: int | None = None, offset: int = 0
) -> list[Technician]:
    clause, page_params = page_clause(limit, offset)
    return list_records(
        store,
        Technician,
        f"SELECT {_COLUMNS} FROM technicians WHERE (? = 0 OR active = 1) ORDER BY code{clause}",
        (1 if active_only else 0, *page_params),
    )


def set_technician_active(
    store: Store, *, actor: str, technician_id: int, active: bool
) -> Technician:
    with store.mutation(actor) as actor:
        technician = get_technician(store, technician_id)
        flip_active(
            store,
            actor=actor,
            table="technicians",
            entity_type="technician",
            entity_id=technician_id,
            code=technician.code,
            current=technician.active,
            active=active,
            action="technician.activate" if active else "technician.deactivate",
        )
    return get_technician(store, technician_id)
