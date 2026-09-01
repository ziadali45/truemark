"""Certification analytics: issuers, titles, portfolios, revocations."""

from helpers import ACTOR, make_technician
from truemark.certifications import record_certification, revoke_certification
from truemark.certifications_analytics import (
    issuer_mix,
    revocation_profile,
    technician_portfolio,
    title_coverage,
    validity_profile,
)
from truemark.store import Store


def certify(
    store: Store,
    technician_id: int,
    code: str,
    *,
    title: str = "Pressure Safety",
    issuer: str = "National Board",
    issued_on: str = "2026-01-01",
    expires_on: str = "2028-01-01",
) -> int:
    return record_certification(
        store,
        actor=ACTOR,
        code=code,
        technician_id=technician_id,
        title=title,
        issued_on=issued_on,
        expires_on=expires_on,
        issuer=issuer,
    ).id


def test_issuer_title_and_portfolio(store: Store) -> None:
    senior = make_technician(store, code="T01", level=5)
    junior = make_technician(store, code="T02", level=2)
    certify(store, senior.id, "CERT-1")
    certify(
        store,
        junior.id,
        "CERT-2",
        title="Electrical Safety",
        issued_on="2024-01-01",
        expires_on="2025-01-01",
    )
    mix = issuer_mix(store, as_of="2026-06-01")
    assert mix[0].issuer == "National Board"
    assert mix[0].current == 1
    assert mix[0].verdict == "one body carries the book"
    coverage = {row.title: row for row in title_coverage(store, as_of="2026-06-01")}
    assert coverage["Pressure Safety"].verdict == "single holder"
    assert coverage["Electrical Safety"].verdict == "nobody currently holds this"
    assert coverage["Electrical Safety"].lapsed_holders == 1
    portfolio = technician_portfolio(store, as_of="2026-06-01")
    assert portfolio[0].technician_id == junior.id
    assert portfolio[0].verdict == "nothing current"


def test_validity_and_revocation_profiles(store: Store) -> None:
    tech = make_technician(store, code="T01", level=3)
    first = certify(store, tech.id, "CERT-1", expires_on="2027-01-01")
    certify(store, tech.id, "CERT-2", issued_on="2026-02-01", expires_on="2027-02-01")
    revoke_certification(
        store,
        actor=ACTOR,
        certification_id=first,
        revoked_on="2026-06-01",
        reason="assessment falsified",
    )
    validity = validity_profile(store)
    assert validity[0].certifications == 2
    assert validity[0].median_term_days == 365.0
    revocations = revocation_profile(store)
    assert revocations[0].revoked == 1
    assert revocations[0].reasons == "assessment falsified"
    assert revocations[0].verdict == "isolated revocation"


def test_issuer_title_validity_branches(store: Store) -> None:
    first = make_technician(store, code="T01", level=5)
    second = make_technician(store, code="T02", level=3)
    third = make_technician(store, code="T03", level=2)
    certify(store, first.id, "CERT-A", issuer="")
    certify(store, second.id, "CERT-B")
    certify(store, third.id, "CERT-C")
    mix = {row.issuer: row for row in issuer_mix(store, as_of="2026-06-01")}
    assert mix["(unrecorded)"].verdict == "issuer not recorded"
    assert mix["National Board"].verdict == "one body carries the book"
    coverage = {row.title: row for row in title_coverage(store, as_of="2026-06-01")}
    assert coverage["Pressure Safety"].verdict == "layered cover"
    assert coverage["Pressure Safety"].current_holders == 3
    validity = validity_profile(store)
    assert validity[0].verdict == "ordinary term"
    portfolio = technician_portfolio(store, as_of="2026-06-01")
    assert all(row.verdict == "standing current" for row in portfolio)


def test_thin_bench_lapsed_and_revocation_pattern(store: Store) -> None:
    first = make_technician(store, code="T01", level=5)
    second = make_technician(store, code="T02", level=3)
    certify(store, first.id, "CERT-T1")
    certify(store, second.id, "CERT-T2")
    certify(
        store,
        first.id,
        "CERT-OLD",
        title="Old Title",
        issued_on="2023-01-01",
        expires_on="2025-01-01",
    )
    coverage = {row.title: row for row in title_coverage(store, as_of="2026-06-01")}
    assert coverage["Pressure Safety"].verdict == "thin bench"
    portfolio = {row.technician_id: row for row in technician_portfolio(store, as_of="2026-06-01")}
    assert portfolio[first.id].verdict == "some credentials lapsed"
    for index in range(3):
        cert_id = certify(store, first.id, f"CERT-R{index}", title="Risky Title")
        revoke_certification(
            store,
            actor=ACTOR,
            certification_id=cert_id,
            revoked_on="2026-06-01",
            reason="misuse",
        )
    revocations = {row.title: row for row in revocation_profile(store)}
    assert revocations["Risky Title"].verdict == "pattern, not an event"
    validity = {row.title: row for row in validity_profile(store)}
    assert validity["Old Title"].verdict == "ordinary term"


def test_mixed_terms_and_broad_cover(store: Store) -> None:
    tech = make_technician(store, code="T01", level=5)
    certify(store, tech.id, "CERT-M1", title="Mixed", expires_on="2026-07-01")
    certify(store, tech.id, "CERT-M2", title="Mixed", expires_on="2028-01-01")
    certify(store, tech.id, "CERT-M3", title="Mixed", expires_on="2032-01-01")
    certify(store, tech.id, "CERT-M4", title="Other", expires_on="2028-01-01")
    validity = {row.title: row for row in validity_profile(store)}
    assert validity["Mixed"].verdict == "terms wildly mixed"
    portfolio = technician_portfolio(store, as_of="2026-06-01")
    assert portfolio[0].verdict == "carries broad cover"
    mix = issuer_mix(store, as_of="2026-06-01")
    assert mix[0].verdict == "one body carries the book"


def test_churn_long_terms_and_same_technician(store: Store) -> None:
    tech = make_technician(store, code="T01", level=3)
    certify(store, tech.id, "CERT-S1", title="Short", expires_on="2026-07-01")
    certify(store, tech.id, "CERT-L1", title="Long", expires_on="2033-01-01")
    validity = {row.title: row for row in validity_profile(store)}
    assert validity["Short"].verdict == "renewal churn"
    assert validity["Long"].verdict == "long-dated credentials"
    for index in range(2):
        cert_id = certify(store, tech.id, f"CERT-X{index}", title="Risky")
        revoke_certification(
            store,
            actor=ACTOR,
            certification_id=cert_id,
            revoked_on="2026-06-15",
            reason="misuse again",
        )
    revocations = {row.title: row for row in revocation_profile(store)}
    assert revocations["Risky"].verdict == "same technician repeatedly"
