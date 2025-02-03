"""Multi-branch laboratories: sites and per-branch scoping.

A branch is a physical lab site. Technicians, reference standards
and jobs may carry a branch; a NULL branch means unscoped (the
single-site lab that never created branches keeps working exactly
as before). Scoping is explicit assignment, never inferred, and an
inactive branch accepts no new assignments.
"""

from datetime import date
from typing import NamedTuple

from truemark import records
from truemark.dates import optional_date
from truemark.errors import BlockedError
from truemark.store import Store
from truemark.validation import optional_text, require_code, require_text


class Branch(NamedTuple):
    id: int
    code: str
    name: str
    city: str = ""
    timezone: str = ""
    active: bool = True
    opened_on: date | None = None


_COLUMNS = "id, code, name, city, timezone, active, opened_on"


def create_branch(
    store: Store,
    *,
    actor: str,
    code: str,
    name: str,
    city: str = "",
    timezone: str = "",
    opened_on: str | None = None,
) -> Branch:
    cleaned_code = require_code("code", code)
    cleaned_name = require_text("name", name)
    opened = optional_date("opened_on", opened_on)
    with store.mutation(actor) as actor:
        records.ensure_unique_code(store, "branches", cleaned_code, "branch")
        branch_id = store.insert(
            "INSERT INTO branches (code, name, city, timezone, opened_on) VALUES (?, ?, ?, ?, ?)",
            (
                cleaned_code,
                cleaned_name,
                optional_text("city", city, max_length=120),
                optional_text("timezone", timezone, max_length=64),
                opened.isoformat() if opened else None,
            ),
        )
        records.audit_created(
            store, actor=actor, entity_type="branch", entity_id=branch_id, code=cleaned_code
        )
    return get_branch(store, branch_id)


def get_branch(store: Store, branch_id: int) -> Branch:
    return records.get_record(store, Branch, "branches", _COLUMNS, branch_id, "branch")


def get_branch_by_code(store: Store, code: str) -> Branch:
    return records.get_by_code(store, Branch, "branches", _COLUMNS, code, "branch")


def list_branches(
    store: Store, *, active_only: bool = False, limit: int | None = None, offset: int = 0
) -> list[Branch]:
    return records.list_page(
        store,
        Branch,
        f"SELECT {_COLUMNS} FROM branches WHERE (? = 0 OR active = 1) ORDER BY code",
        (1 if active_only else 0,),
        limit=limit,
        offset=offset,
    )


def set_branch_active(store: Store, *, actor: str, branch_id: int, active: bool) -> Branch:
    with store.mutation(actor) as actor:
        branch = get_branch(store, branch_id)
        if not active:
            open_jobs = store.query_one(
                "SELECT COUNT(*) AS n FROM calibration_jobs WHERE branch_id = ?"
                " AND status NOT IN ('completed', 'cancelled')",
                (branch_id,),
            )
            if open_jobs is not None and int(open_jobs["n"]) > 0:
                raise BlockedError(
                    f"branch {branch.code} still has {int(open_jobs['n'])} open job(s)"
                )
        records.flip_active(
            store,
            actor=actor,
            table="branches",
            entity_type="branch",
            entity_id=branch_id,
            code=branch.code,
            current=branch.active,
            active=active,
            action="branch.activate" if active else "branch.deactivate",
        )
    return get_branch(store, branch_id)


def require_active_branch(store: Store, branch_id: int) -> Branch:
    branch = get_branch(store, branch_id)
    if not branch.active:
        raise BlockedError(f"branch {branch.code} is inactive")
    return branch
