"""Certification analytics: issuers, titles and revocations.

Expiring lists the next lapse; analytics asks what the
credential book rests on. Issuer mix shows dependence on
one awarding body, title coverage names qualifications a
single technician carries, and revocations are read as a
pattern rather than as isolated embarrassments.

Validity terms are compared within a title, because a
one-year and a six-year certificate with the same name
are not the same credential. Portfolios count current
titles rather than paper, so a technician with four
lapsed certificates is not broader cover than one with
a single certificate that is actually in date.
"""

from datetime import date
from statistics import median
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


def _nearest(current: list[Certification]) -> str | None:
    return min(cert.expires_on for cert in current).isoformat() if current else None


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
                nearest_expiry=_nearest(current),
                verdict=verdict,
            )
        )
    return sorted(rows, key=lambda row: (row.current_holders, row.title))


class TechnicianPortfolio(NamedTuple):
    technician_id: int
    current: int
    lapsed: int
    revoked: int
    titles: str
    nearest_expiry: str | None
    verdict: str


def technician_portfolio(store: Store, *, as_of: str) -> list[TechnicianPortfolio]:
    """Credential standing per technician.

    The technician whose every credential lapsed is a
    scheduling constraint nobody wrote down; the one
    carrying five current titles is where cover actually
    lives. Both belong on the same page.
    """
    day = parse_date("as_of", as_of)
    grouped: dict[int, list[Certification]] = {}
    for cert in _all(store):
        grouped.setdefault(cert.technician_id, []).append(cert)
    rows: list[TechnicianPortfolio] = []
    for technician_id, certs in grouped.items():
        current = [cert for cert in certs if _current(cert, day)]
        lapsed = [cert for cert in certs if cert.status == "active" and cert.expires_on < day]
        revoked = [cert for cert in certs if cert.status == "revoked"]
        if revoked and not current:
            verdict = "revoked and nothing current"
        elif not current:
            verdict = "nothing current"
        elif len(current) >= 4:
            verdict = "carries broad cover"
        elif lapsed:
            verdict = "some credentials lapsed"
        else:
            verdict = "standing current"
        rows.append(
            TechnicianPortfolio(
                technician_id=technician_id,
                current=len(current),
                lapsed=len(lapsed),
                revoked=len(revoked),
                titles=", ".join(sorted({cert.title for cert in current})),
                nearest_expiry=_nearest(current),
                verdict=verdict,
            )
        )
    rank = {"revoked and nothing current": 0, "nothing current": 1}
    return sorted(rows, key=lambda row: (rank.get(row.verdict, 2), row.technician_id))


class ValidityProfile(NamedTuple):
    title: str
    certifications: int
    median_term_days: float | None
    shortest_term_days: int | None
    longest_term_days: int | None
    verdict: str


def validity_profile(store: Store) -> list[ValidityProfile]:
    """How long each title's credentials run, issue to expiry.

    Short terms mean constant renewal churn; wildly mixed
    terms for one title usually mean dates were typed from
    memory. The spread is the finding, not the median.
    """
    grouped: dict[str, list[int]] = {}
    for cert in _all(store):
        grouped.setdefault(cert.title, []).append((cert.expires_on - cert.issued_on).days)
    rows: list[ValidityProfile] = []
    for title, terms in grouped.items():
        shortest, longest = min(terms), max(terms)
        if len(terms) >= 3 and longest >= shortest * 3 and shortest > 0:
            verdict = "terms wildly mixed"
        elif median(terms) < 365:
            verdict = "renewal churn"
        elif median(terms) > 1825:
            verdict = "long-dated credentials"
        else:
            verdict = "ordinary term"
        rows.append(
            ValidityProfile(
                title=title,
                certifications=len(terms),
                median_term_days=float(median(terms)),
                shortest_term_days=shortest,
                longest_term_days=longest,
                verdict=verdict,
            )
        )
    return sorted(rows, key=lambda row: row.title)


class RevocationRow(NamedTuple):
    title: str
    revoked: int
    technicians: int
    latest_revoked_on: str | None
    reasons: str
    verdict: str


def revocation_profile(store: Store) -> list[RevocationRow]:
    """Revoked credentials by title, reasons attached.

    One revocation is an event; three under one title is a
    training or supervision pattern. Reasons are listed
    verbatim so the pattern can be argued with.
    """
    grouped: dict[str, list[Certification]] = {}
    for cert in _all(store):
        if cert.status == "revoked":
            grouped.setdefault(cert.title, []).append(cert)
    rows: list[RevocationRow] = []
    for title, certs in grouped.items():
        if len(certs) >= 3:
            verdict = "pattern, not an event"
        elif len({cert.technician_id for cert in certs}) == 1 and len(certs) > 1:
            verdict = "same technician repeatedly"
        else:
            verdict = "isolated revocation"
        rows.append(
            RevocationRow(
                title=title,
                revoked=len(certs),
                technicians=len({cert.technician_id for cert in certs}),
                latest_revoked_on=(
                    max(cert.revoked_on for cert in certs if cert.revoked_on).isoformat()
                    if any(cert.revoked_on for cert in certs)
                    else None
                ),
                reasons="; ".join(
                    sorted({cert.revoke_reason for cert in certs if cert.revoke_reason})
                ),
                verdict=verdict,
            )
        )
    return sorted(rows, key=lambda row: (-row.revoked, row.title))
