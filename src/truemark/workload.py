"""Forward workload forecast from due instruments.

Due instruments become jobs; this forecast buckets expected
arrivals by week so staffing can be planned before the queue
forms, using each instrument's interval and due date.
"""

from datetime import date, timedelta
from typing import NamedTuple

from truemark.dates import parse_date
from truemark.store import Store


class WorkloadWeek(NamedTuple):
    week_start: date
    instruments_due: int
    customers: int
    overdue_carried: int


def workload_forecast(store: Store, *, as_of: str, weeks: int = 8) -> list[WorkloadWeek]:
    day = parse_date("as_of", as_of)
    horizon = day + timedelta(weeks=max(1, min(weeks, 52)))
    rows = store.query_all(
        "SELECT next_due_on, customer_id FROM instruments"
        " WHERE status = 'active' AND next_due_on IS NOT NULL"
        " AND next_due_on < ? ORDER BY next_due_on",
        (horizon.isoformat(),),
    )
    monday = day - timedelta(days=day.weekday())
    buckets: dict[date, list[int]] = {}
    overdue = 0
    for row in rows:
        due = date.fromisoformat(str(row["next_due_on"]))
        if due < monday:
            overdue += 1
            week = monday
        else:
            week = due - timedelta(days=due.weekday())
        buckets.setdefault(week, []).append(int(row["customer_id"]))
    forecast: list[WorkloadWeek] = []
    for offset in range(max(1, min(weeks, 52))):
        week = monday + timedelta(weeks=offset)
        customers = buckets.get(week, [])
        forecast.append(
            WorkloadWeek(
                week_start=week,
                instruments_due=len(customers),
                customers=len(set(customers)),
                overdue_carried=overdue if offset == 0 else 0,
            )
        )
    return forecast
