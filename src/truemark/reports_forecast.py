"""Forecast reports: instruments coming due and jobs promised, by period."""

from datetime import date
from typing import NamedTuple

from truemark.records import row_int as _count
from truemark.records import row_text as _text
from truemark.reports_common import validate_horizon
from truemark.store import Store


class DueForecast(NamedTuple):
    period: str
    instruments: int
    customers: int
    overdue: int


def due_forecast(store: Store, *, as_of: date, months: int = 12) -> list[DueForecast]:
    """Instruments coming due per calendar month from ``as_of``.

    The first period is ``overdue`` for instruments already past due at
    ``as_of``; following periods are ``YYYY-MM`` for the next ``months``
    calendar months. Months with nothing due are omitted, retired
    instruments never appear, and instruments with no due date cannot
    be forecast. ``months`` must be between 1 and 36.
    """
    validate_horizon(months, unit="months", maximum=36)
    rows = store.query_all(
        """
        SELECT CASE WHEN i.next_due_on < ? THEN 'overdue'
                    ELSE substr(i.next_due_on, 1, 7) END AS period,
               COUNT(*) AS instruments,
               COUNT(DISTINCT i.customer_id) AS customers,
               SUM(CASE WHEN i.next_due_on < ? THEN 1 ELSE 0 END) AS overdue
        FROM instruments i
        WHERE i.status = 'active' AND i.next_due_on IS NOT NULL
          AND i.next_due_on < date(?, 'start of month', ?)
        GROUP BY period
        ORDER BY CASE WHEN period = 'overdue' THEN '' ELSE period END
        """,
        (
            as_of.isoformat(),
            as_of.isoformat(),
            as_of.isoformat(),
            f"+{months} months",
        ),
    )
    return [
        DueForecast(
            period=_text(row, "period"),
            instruments=_count(row, "instruments"),
            customers=_count(row, "customers"),
            overdue=_count(row, "overdue"),
        )
        for row in rows
    ]


class PromisedForecast(NamedTuple):
    period: str
    jobs: int
    customers: int
    technicians: int
    value_cents: int


def promised_forecast(store: Store, *, as_of: date, weeks: int = 8) -> list[PromisedForecast]:
    """Open jobs promised per ISO week from ``as_of``.

    The first period is ``overdue`` for jobs already past their
    promised date; following periods are ``YYYY-Www`` ISO weeks for
    the next ``weeks`` weeks. Unpromised open jobs cannot be forecast
    and are excluded, as are completed and cancelled jobs. ``weeks``
    must be between 1 and 26.
    """
    validate_horizon(weeks, unit="weeks", maximum=26)
    rows = store.query_all(
        """
        SELECT CASE WHEN j.promised_on < ? THEN 'overdue'
                    ELSE strftime('%Y-W%W', j.promised_on) END AS period,
               COUNT(*) AS jobs,
               COUNT(DISTINCT i.customer_id) AS customers,
               COUNT(DISTINCT j.technician_id) AS technicians,
               COALESCE(SUM(j.price_cents), 0) AS value_cents
        FROM calibration_jobs j
        JOIN instruments i ON i.id = j.instrument_id
        WHERE j.status NOT IN ('completed', 'cancelled')
          AND j.promised_on IS NOT NULL
          AND j.promised_on < date(?, ?)
        GROUP BY period
        ORDER BY CASE WHEN period = 'overdue' THEN '' ELSE period END
        """,
        (as_of.isoformat(), as_of.isoformat(), f"+{weeks * 7} days"),
    )
    return [
        PromisedForecast(
            period=_text(row, "period"),
            jobs=_count(row, "jobs"),
            customers=_count(row, "customers"),
            technicians=_count(row, "technicians"),
            value_cents=_count(row, "value_cents"),
        )
        for row in rows
    ]
