"""Per-procedure technician authorization matrix.

Authorization is opt-in per procedure: once any authorization
exists for a procedure, only technicians holding a current
active authorization for it may be assigned jobs using it.
Expiry, suspension and revocation all block assignment.
"""

from datetime import date
from typing import NamedTuple

from truemark.dates import parse_date
from truemark.errors import BlockedError, CompetencyError, ValidationError
from truemark.procedures import get_procedure
from truemark.records import (
    audit_change,
    get_record,
    insert_fields,
    list_records,
    update_fields,
    validate_status,
)
from truemark.store import Store
from truemark.technicians import get_technician
from truemark.validation import require_text

STATUSES = ("active", "suspended", "revoked")


class Authorization(NamedTuple):
    id: int
    technician_id: int
    procedure_id: int
    authorized_on: date
    expires_on: date
    authorized_by: str
    status: str
    status_reason: str


_COLUMNS = (
    "id, technician_id, procedure_id, authorized_on, expires_on,"
    " authorized_by, status, status_reason"
)


def authorize(
    store: Store,
    *,
    actor: str,
    technician_id: int,
    procedure_id: int,
    authorized_on: str,
    expires_on: str,
) -> Authorization:
    technician = get_technician(store, technician_id)
    procedure = get_procedure(store, procedure_id)
    if not technician.active:
        raise BlockedError(f"technician {technician.code} is inactive")
    if technician.competency_level < procedure.required_competency:
        raise CompetencyError(
            f"technician {technician.code} level {technician.competency_level} below"
            f" procedure {procedure.code} requirement {procedure.required_competency}"
        )
    granted = parse_date("authorized_on", authorized_on)
    expires = parse_date("expires_on", expires_on)
    if expires <= granted:
        raise ValidationError("expires_on must be after authorized_on")
    with store.mutation(actor) as actor:
        auth_id = insert_fields(
            store,
            "procedure_authorizations",
            {
                "technician_id": technician_id,
                "procedure_id": procedure_id,
                "authorized_on": granted.isoformat(),
                "expires_on": expires.isoformat(),
                "authorized_by": actor,
            },
        )
        detail = f"{technician.code}:{procedure.code}:until {expires}"
        audit_change(store, actor, "authorization.grant", "technician", technician_id, detail)
    return get_authorization(store, auth_id)


def get_authorization(store: Store, authorization_id: int) -> Authorization:
    return get_record(
        store,
        Authorization,
        "procedure_authorizations",
        _COLUMNS,
        authorization_id,
        "authorization",
    )


def set_authorization_status(
    store: Store, *, actor: str, authorization_id: int, status: str, reason: str = ""
) -> Authorization:
    validate_status("authorization", status, STATUSES)
    with store.mutation(actor) as actor:
        current = get_authorization(store, authorization_id)
        if current.status == "revoked" and status != "revoked":
            raise BlockedError("a revoked authorization cannot be reinstated; grant a new one")
        update_fields(
            store,
            "procedure_authorizations",
            authorization_id,
            {
                "status": status,
                "status_reason": require_text("reason", reason) if status != "active" else "",
            },
        )
        audit_change(
            store,
            actor,
            f"authorization.{status}",
            "technician",
            current.technician_id,
            str(authorization_id),
        )
    return get_authorization(store, authorization_id)


def current_authorization(
    store: Store, technician_id: int, procedure_id: int, *, on: date
) -> Authorization | None:
    rows = list_records(
        store,
        Authorization,
        f"SELECT {_COLUMNS} FROM procedure_authorizations"
        " WHERE technician_id = ? AND procedure_id = ? AND status = 'active'"
        " AND authorized_on <= ? AND expires_on >= ?"
        " ORDER BY authorized_on DESC, id DESC LIMIT 1",
        (technician_id, procedure_id, on.isoformat(), on.isoformat()),
    )
    return rows[0] if rows else None


def require_authorized(store: Store, technician_id: int, procedure_id: int, *, on: date) -> None:
    """Block assignment when the procedure uses authorizations.

    Procedures with no authorization records at all stay open to
    any competent technician; once the matrix is in use for a
    procedure, an expired, suspended or missing authorization
    refuses the assignment.
    """
    row = store.query_one(
        "SELECT id FROM procedure_authorizations WHERE procedure_id = ? LIMIT 1",
        (procedure_id,),
    )
    if row is None:
        return
    if current_authorization(store, technician_id, procedure_id, on=on) is None:
        technician = get_technician(store, technician_id)
        procedure = get_procedure(store, procedure_id)
        raise CompetencyError(
            f"technician {technician.code} is not currently authorized"
            f" for procedure {procedure.code} on {on}"
        )
