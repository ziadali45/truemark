"""Accreditation renewal: dated tasks, outcomes, certificates.

Renewal planning works backwards from scope expiry, so
assessment preparation, evidence gathering and corrective
action each get a dated owner instead of a shared hope.
Certificate register entries are judged on validity
overlap: a renewed scope whose certificate starts after
the old one ends has a gap customers can find, however
tidy the assessment outcome looked on the day.
"""

import sqlite3
from datetime import date, timedelta
from typing import NamedTuple

from truemark.accreditation import AccreditationScope
from truemark.accreditation_checks import list_scopes
from truemark.accreditation_readiness import expiry_horizon
from truemark.dates import parse_date
from truemark.errors import ValidationError
from truemark.store import Store


class RenewalTask(NamedTuple):
    scope_code: str
    task: str
    due_on: date
    days_left: int
    overdue: bool


def renewal_plan(store: Store, *, as_of: str, within_days: int = 365) -> list[RenewalTask]:
    """Dated renewal tasks counted back from validity end.

    Renewal fails by drift, not by decision, so each step
    gets a date before the year it protects.
    """
    if not 30 <= within_days <= 1095:
        raise ValidationError("within_days must be between 30 and 1095")
    day = parse_date("as_of", as_of)
    offsets = (
        ("evidence pack assembled", 180),
        ("internal audit of scope complete", 150),
        ("renewal application submitted", 120),
        ("assessment visit held", 60),
        ("findings closed", 30),
    )
    tasks: list[RenewalTask] = []
    for row in expiry_horizon(store, as_of=as_of, within_days=within_days):
        if row.valid_to is None:
            continue
        for task, offset in offsets:
            due = row.valid_to - timedelta(days=offset)
            tasks.append(
                RenewalTask(
                    scope_code=row.scope_code,
                    task=task,
                    due_on=due,
                    days_left=(due - day).days,
                    overdue=due < day,
                )
            )
    return sorted(tasks, key=lambda task: (task.due_on, task.scope_code, task.task))


class OutcomeSummary(NamedTuple):
    outcome: str
    assessments: int
    scopes: int
    latest_on: date | None
    share_pct: float | None


def assessment_outcomes(store: Store) -> list[OutcomeSummary]:
    """Assessment outcomes across every scope, adverse first."""
    rows = store.query_all(
        "SELECT outcome, COUNT(*) AS n, COUNT(DISTINCT scope_id) AS scopes,"
        " MAX(assessed_on) AS latest FROM scope_assessments GROUP BY outcome"
    )
    total = sum(int(row["n"]) for row in rows)
    rank = {"suspended": 0, "reduced": 1, "extended": 2, "confirmed": 3}
    summaries = [
        OutcomeSummary(
            outcome=str(row["outcome"]),
            assessments=int(row["n"]),
            scopes=int(row["scopes"]),
            latest_on=date.fromisoformat(str(row["latest"])) if row["latest"] else None,
            share_pct=round(100.0 * int(row["n"]) / total, 1) if total else None,
        )
        for row in rows
    ]
    return sorted(summaries, key=lambda row: rank.get(row.outcome, 4))


class CertificateRow(NamedTuple):
    certificate_ref: str
    accrediting_body: str
    scopes: int
    parameters: str
    nearest_expiry: date | None
    suspended: int
    verdict: str


def certificate_register(store: Store, *, as_of: str) -> list[CertificateRow]:
    """Scopes grouped by the certificate that carries them.

    One certificate expiring takes every scope printed on
    it; unreferenced claims are named, not hidden.
    """
    day = parse_date("as_of", as_of)
    groups: dict[str, list[AccreditationScope]] = {}
    for scope in list_scopes(store):
        groups.setdefault(scope.certificate_ref or "(no certificate ref)", []).append(scope)
    rows: list[CertificateRow] = []
    for ref, scopes in groups.items():
        expiries = [scope.valid_to for scope in scopes if scope.valid_to is not None]
        nearest = min(expiries) if expiries else None
        suspended = sum(1 for scope in scopes if scope.status == "suspended")
        if ref == "(no certificate ref)":
            verdict = "unreferenced claims"
        elif nearest is not None and nearest < day:
            verdict = "certificate expired"
        elif nearest is not None and (nearest - day).days <= 180:
            verdict = "renewal window open"
        elif suspended:
            verdict = "carries suspended scopes"
        else:
            verdict = "standing"
        rows.append(
            CertificateRow(
                certificate_ref=ref,
                accrediting_body=", ".join(
                    sorted({scope.accrediting_body for scope in scopes if scope.accrediting_body})
                )
                or "(none recorded)",
                scopes=len(scopes),
                parameters=", ".join(sorted({scope.parameter for scope in scopes})),
                nearest_expiry=nearest,
                suspended=suspended,
                verdict=verdict,
            )
        )
    rank = {"certificate expired": 0, "unreferenced claims": 1, "renewal window open": 2}
    return sorted(rows, key=lambda row: (rank.get(row.verdict, 3), row.certificate_ref))


class AssessorHistory(NamedTuple):
    assessor: str
    assessments: int
    scopes_seen: int
    adverse: int
    confirmed: int
    latest_on: date | None
    overdue_followups: int
    verdict: str


def assessor_history(store: Store, *, as_of: str) -> list[AssessorHistory]:
    """Who has assessed the lab, and how those visits landed.

    Per-scope history hides the assessor pattern: one who
    keeps reducing scope, or whose follow-ups pass unvisited,
    is a relationship to manage before the next cycle.
    Follow-ups count only the latest assessment per scope.
    """
    day = parse_date("as_of", as_of)
    rows = store.query_all(
        "SELECT assessor, scope_id, assessed_on, outcome, next_assessment_on"
        " FROM scope_assessments ORDER BY assessed_on, id"
    )
    latest: dict[int, sqlite3.Row] = {}
    for row in rows:
        latest[int(row["scope_id"])] = row
    overdue_by: dict[str, int] = {}
    for row in latest.values():
        due = row["next_assessment_on"]
        if due is not None and date.fromisoformat(str(due)) < day:
            name = str(row["assessor"])
            overdue_by[name] = overdue_by.get(name, 0) + 1
    grouped: dict[str, list[sqlite3.Row]] = {}
    for row in rows:
        grouped.setdefault(str(row["assessor"]), []).append(row)
    history: list[AssessorHistory] = []
    for assessor, visits in grouped.items():
        adverse = sum(1 for visit in visits if visit["outcome"] in ("reduced", "suspended"))
        confirmed = sum(1 for visit in visits if visit["outcome"] == "confirmed")
        overdue = overdue_by.get(assessor, 0)
        if adverse and adverse >= confirmed:
            verdict = "adverse pattern"
        elif overdue:
            verdict = "follow-ups overdue"
        elif adverse:
            verdict = "mostly confirming"
        else:
            verdict = "clean history"
        history.append(
            AssessorHistory(
                assessor=assessor,
                assessments=len(visits),
                scopes_seen=len({int(visit["scope_id"]) for visit in visits}),
                adverse=adverse,
                confirmed=confirmed,
                latest_on=max(date.fromisoformat(str(visit["assessed_on"])) for visit in visits),
                overdue_followups=overdue,
                verdict=verdict,
            )
        )
    return sorted(history, key=lambda row: (-row.adverse, -row.overdue_followups, row.assessor))


class ExpiryQuarter(NamedTuple):
    quarter: str
    scopes_expiring: int
    parameters: str
    cumulative_scopes: int
    cumulative_pct: float | None
    verdict: str


def validity_timeline(store: Store, *, as_of: str, quarters: int = 8) -> list[ExpiryQuarter]:
    """Scope expiries bucketed by calendar quarter ahead.

    Five scopes expiring in one quarter is one negotiation;
    the same five spread over two years is routine. Expired
    scopes land in the first bucket, named by the verdict.
    """
    if quarters < 1 or quarters > 20:
        raise ValidationError("quarters must be between 1 and 20")
    day = parse_date("as_of", as_of)
    active = [scope for scope in list_scopes(store) if scope.status == "active"]
    dated = [(scope, scope.valid_to) for scope in active if scope.valid_to is not None]
    buckets: dict[tuple[int, int], list[AccreditationScope]] = {}
    for scope, valid_to in dated:
        key = (valid_to.year, (valid_to.month - 1) // 3 + 1)
        buckets.setdefault(key, []).append(scope)
    start_key = (day.year, (day.month - 1) // 3 + 1)
    rows: list[ExpiryQuarter] = []
    cumulative = 0
    year, quarter = start_key
    for _ in range(quarters):
        if (year, quarter) == start_key:
            expiring = [
                scope
                for (bucket_year, bucket_quarter), scopes in buckets.items()
                if (bucket_year, bucket_quarter) <= start_key
                for scope in scopes
            ]
        else:
            expiring = buckets.get((year, quarter), [])
        cumulative += len(expiring)
        expired_here = sum(
            1 for scope in expiring if scope.valid_to is not None and scope.valid_to < day
        )
        if expired_here:
            verdict = "carries expired scopes"
        elif len(expiring) >= 4:
            verdict = "renewal cluster"
        elif expiring:
            verdict = "routine renewal"
        else:
            verdict = "quiet quarter"
        rows.append(
            ExpiryQuarter(
                quarter=f"{year}-Q{quarter}",
                scopes_expiring=len(expiring),
                parameters=", ".join(sorted({scope.parameter for scope in expiring})),
                cumulative_scopes=cumulative,
                cumulative_pct=round(100.0 * cumulative / len(dated), 1) if dated else None,
                verdict=verdict,
            )
        )
        quarter += 1
        if quarter > 4:
            quarter = 1
            year += 1
    return rows
