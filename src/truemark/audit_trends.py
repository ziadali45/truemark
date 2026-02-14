"""Audit finding recurrence, trend and escalation.

A single finding is an event; the same clause failing audit after
audit is a system that did not learn. Recurrence groups findings by
normalised clause in a look-back window and flags the sharpest
case: a finding raised after an earlier one on the clause closed,
so the corrective action did not hold. Escalation freezes that
evidence into a tracked record management review owns.
"""

from datetime import date, timedelta
from typing import NamedTuple

from truemark.dates import parse_date
from truemark.errors import ValidationError
from truemark.store import Store


class ClauseRecurrence(NamedTuple):
    clause: str
    occurrences: int
    audits_spanned: int
    open_count: int
    closed_count: int
    major_count: int
    first_raised_on: date
    last_raised_on: date
    repeat_after_closure: bool
    level: str


def clause_key(clause: str) -> str:
    """Normalise a clause reference so spacing and case do not split it."""
    return " ".join(clause.split()).lower()


def _level(occurrences: int, majors: int, repeat_after_closure: bool) -> str:
    if repeat_after_closure and (majors >= 1 or occurrences >= 3):
        return "critical"
    if occurrences >= 3 or majors >= 2 or repeat_after_closure:
        return "escalate"
    return "watch"


def _window_rows(store: Store, as_of: date, window_days: int) -> list[dict[str, object]]:
    since = as_of - timedelta(days=window_days)
    rows = store.query_all(
        "SELECT f.audit_id, f.code, f.clause, f.severity, f.status,"
        " f.raised_on, f.closed_on, a.code AS audit_code"
        " FROM audit_findings f JOIN internal_audits a ON a.id = f.audit_id"
        " WHERE TRIM(f.clause) <> '' AND f.raised_on > ? AND f.raised_on <= ?"
        " ORDER BY f.raised_on, f.code",
        (since.isoformat(), as_of.isoformat()),
    )
    return [dict(row) for row in rows]


def _repeat_after_closure(rows: list[dict[str, object]]) -> bool:
    closed = [str(row["closed_on"]) for row in rows if row["closed_on"] is not None]
    return bool(closed) and any(str(row["raised_on"]) > min(closed) for row in rows)


def recurrence_report(
    store: Store, *, as_of: str, window_days: int = 730, min_occurrences: int = 2
) -> list[ClauseRecurrence]:
    """Clauses failing repeatedly inside the window, worst first."""
    if not 30 <= window_days <= 3650:
        raise ValidationError("window_days must be between 30 and 3650")
    if not 2 <= min_occurrences <= 20:
        raise ValidationError("min_occurrences must be between 2 and 20")
    day = parse_date("as_of", as_of)
    grouped: dict[str, list[dict[str, object]]] = {}
    for row in _window_rows(store, day, window_days):
        grouped.setdefault(clause_key(str(row["clause"])), []).append(row)
    report: list[ClauseRecurrence] = []
    for rows in grouped.values():
        if len(rows) < min_occurrences:
            continue
        majors = sum(1 for row in rows if row["severity"] == "major")
        repeat = _repeat_after_closure(rows)
        report.append(
            ClauseRecurrence(
                str(rows[-1]["clause"]).strip(),
                len(rows),
                len({int(str(row["audit_id"])) for row in rows}),
                sum(1 for row in rows if row["status"] == "open"),
                sum(1 for row in rows if row["status"] == "closed"),
                majors,
                date.fromisoformat(str(rows[0]["raised_on"])),
                date.fromisoformat(str(rows[-1]["raised_on"])),
                repeat,
                _level(len(rows), majors, repeat),
            )
        )
    rank = {"critical": 0, "escalate": 1, "watch": 2}
    return sorted(report, key=lambda entry: (rank[entry.level], -entry.occurrences, entry.clause))


class ClauseOccurrence(NamedTuple):
    finding_code: str
    audit_code: str
    severity: str
    status: str
    raised_on: date
    closed_on: date | None
    days_open: int


def clause_history(store: Store, *, clause: str, as_of: str) -> list[ClauseOccurrence]:
    """Every finding ever raised on one clause, oldest first."""
    key = clause_key(clause)
    if not key:
        raise ValidationError("clause must not be blank")
    day = parse_date("as_of", as_of)
    rows = store.query_all(
        "SELECT f.code, f.clause, f.severity, f.status, f.raised_on, f.closed_on,"
        " a.code AS audit_code"
        " FROM audit_findings f JOIN internal_audits a ON a.id = f.audit_id"
        " ORDER BY f.raised_on, f.code",
        (),
    )
    history: list[ClauseOccurrence] = []
    for row in rows:
        if clause_key(str(row["clause"])) != key:
            continue
        raised = date.fromisoformat(str(row["raised_on"]))
        closed = date.fromisoformat(str(row["closed_on"])) if row["closed_on"] else None
        history.append(
            ClauseOccurrence(
                str(row["code"]),
                str(row["audit_code"]),
                str(row["severity"]),
                str(row["status"]),
                raised,
                closed,
                max(0, ((closed or day) - raised).days),
            )
        )
    return history


class TrendQuarter(NamedTuple):
    period: str
    raised: int
    majors: int
    closed: int
    median_days_to_close: float | None
    open_at_period_end: int
    major_share_pct: float


def _quarter_start(day: date) -> date:
    return date(day.year, 3 * ((day.month - 1) // 3) + 1, 1)


def _shift_quarter(start: date, quarters: int) -> date:
    month_index = start.year * 12 + (start.month - 1) + 3 * quarters
    return date(month_index // 12, month_index % 12 + 1, 1)


def _median(values: list[int]) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return float(ordered[middle])
    return (ordered[middle - 1] + ordered[middle]) / 2


def trend_report(store: Store, *, as_of: str, quarters: int = 8) -> list[TrendQuarter]:
    """Quarterly finding flow ending with the quarter containing as_of."""
    if not 1 <= quarters <= 20:
        raise ValidationError("quarters must be between 1 and 20")
    day = parse_date("as_of", as_of)
    rows = store.query_all(
        "SELECT severity, status, raised_on, closed_on FROM audit_findings"
        " WHERE raised_on <= ? ORDER BY raised_on",
        (day.isoformat(),),
    )
    findings = [
        (
            str(row["severity"]),
            date.fromisoformat(str(row["raised_on"])),
            date.fromisoformat(str(row["closed_on"])) if row["closed_on"] else None,
        )
        for row in rows
    ]
    current = _quarter_start(day)
    trend: list[TrendQuarter] = []
    for back in range(quarters - 1, -1, -1):
        start = _shift_quarter(current, -back)
        end = _shift_quarter(start, 1) - timedelta(days=1)
        raised_here = [item for item in findings if start <= item[1] <= end]
        closed_here = [
            (item[2] - item[1]).days
            for item in findings
            if item[2] is not None and start <= item[2] <= end
        ]
        majors = sum(1 for item in raised_here if item[0] == "major")
        trend.append(
            TrendQuarter(
                period=f"{start.year}-Q{(start.month - 1) // 3 + 1}",
                raised=len(raised_here),
                majors=majors,
                closed=len(closed_here),
                median_days_to_close=_median(closed_here),
                open_at_period_end=sum(
                    1 for item in findings if item[1] <= end and (item[2] is None or item[2] > end)
                ),
                major_share_pct=round(100.0 * majors / len(raised_here), 1) if raised_here else 0.0,
            )
        )
    return trend
