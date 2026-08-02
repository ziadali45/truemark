"""Certification analytics: issuers, titles and revocations.

Expiring lists the next lapse; analytics asks what the
credential book rests on. Issuer mix shows dependence on
one awarding body, title coverage names qualifications a
single technician carries, and revocations are read as a
pattern rather than as isolated embarrassments.
"""

from datetime import date
from typing import NamedTuple

from truemark.certifications import Certification, list_certifications
from truemark.dates import parse_date
from truemark.store import Store


def _all(store: Store) -> list[Certification]:
    rows: list[Certification] = []
    offset = 0
    while True:
        page = list_certifications(store, limit=500, offset=offset)
        rows.extend(page)
        if len(page) < 500:
            return rows
        offset += 500


def _current(cert: Certification, day: date) -> bool:
    return cert.status == "active" and cert.issued_on <= day <= cert.expires_on


class IssuerMix(NamedTuple):
    issuer: str
    certifications: int
    current: int
    technicians: int
    share_pct: float | None
    verdict: str


def issuer_mix(store: Store, *, as_of: str) -> list[IssuerMix]:
    """Credentials grouped by awarding body.

    One issuer carrying most of the book means its fee,
    timetable and standards changes are the lab's problem
    too. Blank issuers are named: an unrecorded awarding
    body cannot be verified with anyone.
    """
    day = parse_date("as_of", as_of)
    certs = _all(store)
    grouped: dict[str, list[Certification]] = {}
    for cert in certs:
        grouped.setdefault(cert.issuer or "(unrecorded)", []).append(cert)
    rows: list[IssuerMix] = []
    for issuer, mine in grouped.items():
        share = round(100.0 * len(mine) / len(certs), 1) if certs else None
        if issuer == "(unrecorded)":
            verdict = "issuer not recorded"
        elif share is not None and share >= 60:
            verdict = "one body carries the book"
        elif share is not None and share >= 40:
            verdict = "material dependence"
        else:
            verdict = "ordinary mix"
        rows.append(
            IssuerMix(
                issuer=issuer,
                certifications=len(mine),
                current=sum(1 for cert in mine if _current(cert, day)),
                technicians=len({cert.technician_id for cert in mine}),
                share_pct=share,
                verdict=verdict,
            )
        )
    return sorted(rows, key=lambda row: (-row.certifications, row.issuer))


class TitleCoverage(NamedTuple):
    title: str
    current_holders: int
    lapsed_holders: int
    nearest_expiry: str | None
    verdict: str


def title_coverage(store: Store, *, as_of: str) -> list[TitleCoverage]:
    """Current holders per qualification title.

    A title held by one technician is a resignation away
    from a scope the lab can no longer staff, however
    healthy the overall credential count looks. Lapsed
    holders count separately: they are the fastest renewal.
    """
    day = parse_date("as_of", as_of)
    grouped: dict[str, list[Certification]] = {}
    for cert in _all(store):
        if cert.status == "active":
            grouped.setdefault(cert.title, []).append(cert)
    rows: list[TitleCoverage] = []
    for title, certs in grouped.items():
        current = [cert for cert in certs if _current(cert, day)]
        holders = {cert.technician_id for cert in current}
        lapsed = {cert.technician_id for cert in certs if cert.expires_on < day} - holders
        if not holders:
            verdict = "nobody currently holds this"
        elif len(holders) == 1:
            verdict = "single holder"
        elif len(holders) == 2:
            verdict = "thin bench"
        else:
            verdict = "layered cover"
        rows.append(
            TitleCoverage(
                title=title,
                current_holders=len(holders),
                lapsed_holders=len(lapsed),
                nearest_expiry=(
                    min(cert.expires_on for cert in current).isoformat() if current else None
                ),
                verdict=verdict,
            )
        )
    return sorted(rows, key=lambda row: (row.current_holders, row.title))
