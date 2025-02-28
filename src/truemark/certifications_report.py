"""Expiry reporting for certifications and authorizations."""

from typing import NamedTuple

from truemark.dates import parse_date
from truemark.store import Store


class ExpiringCredential(NamedTuple):
    kind: str
    code: str
    technician_code: str
    title: str
    expires_on: str
    days_left: int
    expired: bool


def expiring_credentials(
    store: Store, *, as_of: str, within_days: int = 90
) -> list[ExpiringCredential]:
    """Certifications and authorizations expiring inside the horizon."""
    day = parse_date("as_of", as_of)
    horizon = day.fromordinal(day.toordinal() + within_days)
    certs = store.query_all(
        "SELECT c.code AS code, t.code AS technician_code, c.title AS title,"
        " c.expires_on AS expires_on FROM technician_certifications c"
        " JOIN technicians t ON t.id = c.technician_id"
        " WHERE c.status = 'active' AND c.expires_on <= ? ORDER BY c.expires_on, c.code",
        (horizon.isoformat(),),
    )
    auths = store.query_all(
        "SELECT p.code AS code, t.code AS technician_code, p.name AS title,"
        " a.expires_on AS expires_on FROM procedure_authorizations a"
        " JOIN technicians t ON t.id = a.technician_id"
        " JOIN procedures p ON p.id = a.procedure_id"
        " WHERE a.status = 'active' AND a.expires_on <= ? ORDER BY a.expires_on, p.code",
        (horizon.isoformat(),),
    )
    result: list[ExpiringCredential] = []
    for kind, rows in (("certification", certs), ("authorization", auths)):
        for row in rows:
            expires = parse_date("expires_on", str(row["expires_on"]))
            result.append(
                ExpiringCredential(
                    kind,
                    str(row["code"]),
                    str(row["technician_code"]),
                    str(row["title"]),
                    expires.isoformat(),
                    (expires - day).days,
                    expires < day,
                )
            )
    result.sort(key=lambda item: (item.expires_on, item.kind, item.code))
    return result


def credential_coverage(store: Store, *, as_of: str) -> dict[str, object]:
    """Headline counts of current versus lapsed credentials."""
    day = parse_date("as_of", as_of).isoformat()
    cert_row = store.query_one(
        "SELECT SUM(CASE WHEN expires_on >= ? THEN 1 ELSE 0 END) AS current_count,"
        " SUM(CASE WHEN expires_on < ? THEN 1 ELSE 0 END) AS lapsed_count"
        " FROM technician_certifications WHERE status = 'active'",
        (day, day),
    )
    auth_row = store.query_one(
        "SELECT SUM(CASE WHEN expires_on >= ? THEN 1 ELSE 0 END) AS current_count,"
        " SUM(CASE WHEN expires_on < ? THEN 1 ELSE 0 END) AS lapsed_count"
        " FROM procedure_authorizations WHERE status = 'active'",
        (day, day),
    )
    return {
        "as_of": day,
        "certifications_current": int(cert_row["current_count"] or 0) if cert_row else 0,
        "certifications_lapsed": int(cert_row["lapsed_count"] or 0) if cert_row else 0,
        "authorizations_current": int(auth_row["current_count"] or 0) if auth_row else 0,
        "authorizations_lapsed": int(auth_row["lapsed_count"] or 0) if auth_row else 0,
    }
