"""Authorization matrix reporting."""

from typing import NamedTuple

from truemark.dates import parse_date
from truemark.store import Store


class MatrixRow(NamedTuple):
    procedure_code: str
    technician_code: str
    status: str
    expires_on: str
    current: bool


def authorization_matrix(store: Store, *, as_of: str) -> list[MatrixRow]:
    """Every authorization with whether it is in force on ``as_of``."""
    day = parse_date("as_of", as_of)
    rows = store.query_all(
        "SELECT p.code AS procedure_code, t.code AS technician_code,"
        " a.status AS status, a.expires_on AS expires_on, a.authorized_on AS authorized_on"
        " FROM procedure_authorizations a"
        " JOIN procedures p ON p.id = a.procedure_id"
        " JOIN technicians t ON t.id = a.technician_id"
        " ORDER BY p.code, t.code, a.authorized_on"
    )
    return [
        MatrixRow(
            str(r["procedure_code"]),
            str(r["technician_code"]),
            str(r["status"]),
            str(r["expires_on"]),
            str(r["status"]) == "active"
            and str(r["authorized_on"]) <= day.isoformat() <= str(r["expires_on"]),
        )
        for r in rows
    ]


def unauthorized_procedures(store: Store, *, as_of: str) -> list[str]:
    """Procedures using the matrix but with nobody currently authorized."""
    day = parse_date("as_of", as_of).isoformat()
    rows = store.query_all(
        "SELECT p.code AS code FROM procedures p"
        " WHERE EXISTS (SELECT 1 FROM procedure_authorizations a"
        " WHERE a.procedure_id = p.id)"
        " AND NOT EXISTS (SELECT 1 FROM procedure_authorizations a"
        " WHERE a.procedure_id = p.id AND a.status = 'active'"
        " AND a.authorized_on <= ? AND a.expires_on >= ?)"
        " ORDER BY p.code",
        (day, day),
    )
    return [str(r["code"]) for r in rows]


def unauthorized_summary(store: Store, *, as_of: str) -> dict[str, list[str]]:
    """Procedures with nobody authorized, labelled for the operator."""
    return {"procedures": unauthorized_procedures(store, as_of=as_of)}
