"""Data-quality workload: who closes findings, and how fast.

The remediation queue orders findings; this module judges
the people and the pace. A resolver waiving most of what
they touch is making policy one finding at a time, and a
week that closes by acceptance is not a fixing week, so
both are measured apart from the queue itself.
"""

from typing import NamedTuple

from truemark.errors import ValidationError
from truemark.store import Store


class ResolverRow(NamedTuple):
    resolver: str
    claimed: int
    resolved: int
    waived: int
    waived_pct: float | None
    oldest_claim_age_days: int | None
    verdict: str


def resolver_workload(store: Store) -> list[ResolverRow]:
    """Who is carrying remediation, and how they close it.

    The queue shows findings; this shows people. A resolver
    waiving most of what they touch is making policy one
    finding at a time, and a claim ageing untouched is a
    queue that only looks owned. Unclaimed findings are
    named as their own row so the gap cannot hide.
    """
    rows = store.query_all(
        "SELECT CASE WHEN status = 'open' THEN '(unclaimed)'"
        " WHEN resolved_by = '' THEN '(unnamed)' ELSE resolved_by END AS resolver,"
        " SUM(status = 'acknowledged') AS claimed,"
        " SUM(status = 'resolved') AS resolved,"
        " SUM(status = 'waived') AS waived,"
        " MAX(CASE WHEN status = 'acknowledged' THEN age_days END) AS oldest_claim"
        " FROM data_quality_findings GROUP BY resolver"
    )
    workload: list[ResolverRow] = []
    for row in rows:
        claimed = int(row["claimed"] or 0)
        resolved = int(row["resolved"] or 0)
        waived = int(row["waived"] or 0)
        closed = resolved + waived
        waived_pct = round(100.0 * waived / closed, 1) if closed else None
        oldest = row["oldest_claim"]
        if str(row["resolver"]) == "(unclaimed)":
            verdict = "needs an owner"
        elif waived_pct is not None and waived_pct >= 50 and closed >= 3:
            verdict = "waiving more than fixing"
        elif oldest is not None and int(oldest) > 90:
            verdict = "claims ageing untouched"
        elif claimed:
            verdict = "carrying live claims"
        else:
            verdict = "closes what they touch"
        workload.append(
            ResolverRow(
                resolver=str(row["resolver"]),
                claimed=claimed,
                resolved=resolved,
                waived=waived,
                waived_pct=waived_pct,
                oldest_claim_age_days=int(oldest) if oldest is not None else None,
                verdict=verdict,
            )
        )
    return sorted(workload, key=lambda row: (-row.claimed, -row.resolved, row.resolver))


class ClosureWeek(NamedTuple):
    week_start: str
    resolved: int
    waived: int
    closed: int
    waived_pct: float | None
    verdict: str


def closure_velocity(store: Store, *, weeks: int = 8) -> list[ClosureWeek]:
    """Findings closed per week, resolved beside waived.

    A queue can shrink two ways: fixing data or accepting
    it. Weekly velocity separates the two, so a good month
    built on waivers reads differently from a good month
    built on fixes. Weeks are ISO weeks of the closure
    date, newest last, gaps omitted rather than invented.
    """
    if weeks < 1 or weeks > 52:
        raise ValidationError("weeks must be between 1 and 52")
    rows = store.query_all(
        "SELECT strftime('%Y-%m-%d', resolved_on, 'weekday 1', '-7 days') AS week_start,"
        " SUM(status = 'resolved') AS resolved, SUM(status = 'waived') AS waived"
        " FROM data_quality_findings WHERE resolved_on IS NOT NULL"
        " GROUP BY week_start ORDER BY week_start DESC LIMIT ?",
        (weeks,),
    )
    velocity: list[ClosureWeek] = []
    for row in reversed(rows):
        resolved = int(row["resolved"] or 0)
        waived = int(row["waived"] or 0)
        closed = resolved + waived
        waived_pct = round(100.0 * waived / closed, 1) if closed else None
        if closed == 0:
            verdict = "nothing closed"
        elif waived_pct is not None and waived_pct >= 50:
            verdict = "closing by acceptance"
        elif closed >= 10:
            verdict = "strong fixing week"
        else:
            verdict = "steady fixing"
        velocity.append(
            ClosureWeek(
                week_start=str(row["week_start"]),
                resolved=resolved,
                waived=waived,
                closed=closed,
                waived_pct=waived_pct,
                verdict=verdict,
            )
        )
    return velocity
