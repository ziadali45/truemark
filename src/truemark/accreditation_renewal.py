"""Accreditation renewal: dated tasks, outcomes, certificates."""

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
