"""Turnaround SLA analytics.

Promised dates are commitments; this module measures how the
laboratory keeps them: on-time rate, lateness distribution,
per-technician and per-branch performance, and which open jobs
are forecast to breach based on current queue age.
"""

from datetime import date
from decimal import Decimal
from typing import NamedTuple

from truemark.dates import parse_date
from truemark.records import require_row
from truemark.store import Store


class SlaSummary(NamedTuple):
    completed_jobs: int
    on_time_jobs: int
    late_jobs: int
    on_time_percent: str
    average_lateness_days: str
    worst_lateness_days: int


class SlaBreakdown(NamedTuple):
    group: str
    completed_jobs: int
    late_jobs: int
    on_time_percent: str


class BreachForecast(NamedTuple):
    job_code: str
    promised_on: date
    days_remaining: int
    status: str
    risk: str


def _percent(part: int, whole: int) -> str:
    if whole == 0:
        return "100"
    value = (Decimal(part) * 100 / Decimal(whole)).quantize(Decimal("0.1"))
    return format(value.normalize(), "f")


def sla_summary(store: Store, *, since: str, until: str) -> SlaSummary:
    start = parse_date("since", since)
    end = parse_date("until", until)
    # Aggregation stays in SQL: lateness is a julianday difference,
    # so no completed-job row is loaded into Python to be counted.
    row = require_row(
        store,
        """
        SELECT COUNT(*) AS completed,
               COALESCE(SUM(late > 0), 0) AS late_jobs,
               COALESCE(SUM(CASE WHEN late > 0 THEN late END), 0) AS late_days,
               COALESCE(MAX(late), 0) AS worst
        FROM (
            SELECT CAST(julianday(completed_on) - julianday(promised_on) AS INTEGER) AS late
            FROM calibration_jobs
            WHERE status = 'completed' AND promised_on IS NOT NULL
              AND completed_on BETWEEN ? AND ?
        )
        """,
        (start.isoformat(), end.isoformat()),
        "SLA summary query returned no row",
    )
    completed = int(row["completed"])
    late_jobs = int(row["late_jobs"])
    average = (
        format(
            (Decimal(int(row["late_days"])) / Decimal(late_jobs))
            .quantize(Decimal("0.1"))
            .normalize(),
            "f",
        )
        if late_jobs
        else "0"
    )
    return SlaSummary(
        completed_jobs=completed,
        on_time_jobs=completed - late_jobs,
        late_jobs=late_jobs,
        on_time_percent=_percent(completed - late_jobs, completed),
        average_lateness_days=average,
        worst_lateness_days=max(int(row["worst"]), 0),
    )


# One literal query per dimension: identifiers are never assembled
# into SQL text, and grouping/counting happens in the database.
_BREAKDOWN_SQL = {
    "technician": """
        SELECT COALESCE(t.code, 'unassigned') AS grp, COUNT(*) AS completed,
               SUM(julianday(j.completed_on) > julianday(j.promised_on)) AS late_jobs
        FROM calibration_jobs j
        LEFT JOIN technicians t ON t.id = j.technician_id
        WHERE j.status = 'completed' AND j.promised_on IS NOT NULL
          AND j.completed_on BETWEEN ? AND ?
        GROUP BY grp
        """,
    "branch": """
        SELECT COALESCE(b.code, 'unassigned') AS grp, COUNT(*) AS completed,
               SUM(julianday(j.completed_on) > julianday(j.promised_on)) AS late_jobs
        FROM calibration_jobs j
        LEFT JOIN branches b ON b.id = j.branch_id
        WHERE j.status = 'completed' AND j.promised_on IS NOT NULL
          AND j.completed_on BETWEEN ? AND ?
        GROUP BY grp
        """,
}


def _breakdown(store: Store, dimension: str, since: str, until: str) -> list[SlaBreakdown]:
    rows = store.query_all(_BREAKDOWN_SQL[dimension], (since, until))
    breakdown = [
        SlaBreakdown(
            group=str(row["grp"]),
            completed_jobs=int(row["completed"]),
            late_jobs=int(row["late_jobs"]),
            on_time_percent=_percent(
                int(row["completed"]) - int(row["late_jobs"]), int(row["completed"])
            ),
        )
        for row in rows
    ]
    return sorted(breakdown, key=lambda item: (Decimal(item.on_time_percent), item.group))


def sla_by_technician(store: Store, *, since: str, until: str) -> list[SlaBreakdown]:
    parse_date("since", since)
    parse_date("until", until)
    return _breakdown(store, "technician", since, until)


def sla_by_branch(store: Store, *, since: str, until: str) -> list[SlaBreakdown]:
    parse_date("since", since)
    parse_date("until", until)
    return _breakdown(store, "branch", since, until)


def breach_forecast(store: Store, *, as_of: str) -> list[BreachForecast]:
    """Open jobs ranked by breach risk against their promise."""
    day = parse_date("as_of", as_of)
    rows = store.query_all(
        "SELECT code, promised_on, status FROM calibration_jobs"
        " WHERE status NOT IN ('completed', 'cancelled')"
        " AND promised_on IS NOT NULL ORDER BY promised_on, code"
    )
    forecast: list[BreachForecast] = []
    for row in rows:
        promised = date.fromisoformat(str(row["promised_on"]))
        remaining = (promised - day).days
        if remaining < 0:
            risk = "breached"
        elif remaining <= 2:
            risk = "critical"
        elif remaining <= 7:
            risk = "watch"
        else:
            risk = "comfortable"
        forecast.append(
            BreachForecast(str(row["code"]), promised, remaining, str(row["status"]), risk)
        )
    order = {"breached": 0, "critical": 1, "watch": 2, "comfortable": 3}
    return sorted(forecast, key=lambda item: (order[item.risk], item.days_remaining))
