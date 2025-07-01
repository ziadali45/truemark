"""Forecast accuracy: expected demand against jobs that arrived.

Only complete periods are scored — a period still running would
always look like an under-forecast. Error is signed (actual minus
expected) so systematic bias is visible separately from absolute
error, and coverage reports how often the actual landed inside
the low/high band the forecast published.
"""

from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import NamedTuple

from truemark.demand_forecast import get_forecast
from truemark.demand_history import month_start, period
from truemark.demand_report import forecast_lines
from truemark.store import Store


class LineAccuracy(NamedTuple):
    procedure_id: int
    period: str
    expected_jobs: Decimal
    low_jobs: Decimal
    high_jobs: Decimal
    actual_jobs: int
    error: Decimal
    within_band: bool


class AccuracySummary(NamedTuple):
    forecast_id: int
    code: str
    scored_lines: int
    pending_lines: int
    expected_jobs: Decimal
    actual_jobs: int
    bias: Decimal
    mean_absolute_error: Decimal
    within_band: int
    coverage_percent: Decimal


def _actual_jobs(store: Store, procedure_id: int, period_text: str) -> int:
    row = store.query_one(
        "SELECT COUNT(*) AS total FROM calibration_jobs"
        " WHERE procedure_id = ? AND substr(received_on, 1, 7) = ?",
        (procedure_id, period_text),
    )
    return int(row["total"]) if row is not None else 0


def _percent(part: int, whole: int) -> Decimal:
    if whole == 0:
        return Decimal(0)
    return (Decimal(part) * 100 / Decimal(whole)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)


def line_accuracy(store: Store, forecast_id: int, *, as_of: date) -> list[LineAccuracy]:
    """Scored lines for periods that ended before ``as_of``'s month."""
    current = period(month_start(as_of))
    scored: list[LineAccuracy] = []
    for line in forecast_lines(store, forecast_id):
        if line.period >= current:
            continue
        actual = _actual_jobs(store, line.procedure_id, line.period)
        scored.append(
            LineAccuracy(
                procedure_id=line.procedure_id,
                period=line.period,
                expected_jobs=line.expected_jobs,
                low_jobs=line.low_jobs,
                high_jobs=line.high_jobs,
                actual_jobs=actual,
                error=Decimal(actual) - line.expected_jobs,
                within_band=line.low_jobs <= Decimal(actual) <= line.high_jobs,
            )
        )
    return scored


def accuracy_summary(store: Store, forecast_id: int, *, as_of: date) -> AccuracySummary:
    forecast = get_forecast(store, forecast_id)
    scored = line_accuracy(store, forecast_id, as_of=as_of)
    total_lines = len(forecast_lines(store, forecast_id))
    expected = sum((line.expected_jobs for line in scored), Decimal(0))
    actual = sum(line.actual_jobs for line in scored)
    absolute = sum((abs(line.error) for line in scored), Decimal(0))
    within = sum(1 for line in scored if line.within_band)
    count = len(scored)
    return AccuracySummary(
        forecast_id=forecast.id,
        code=forecast.code,
        scored_lines=count,
        pending_lines=total_lines - count,
        expected_jobs=expected,
        actual_jobs=actual,
        bias=(Decimal(actual) - expected) / count if count else Decimal(0),
        mean_absolute_error=absolute / count if count else Decimal(0),
        within_band=within,
        coverage_percent=_percent(within, count),
    )
