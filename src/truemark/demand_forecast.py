"""Demand forecasting by procedure from job history.

For each active procedure, jobs received in each of the last
``history_months`` complete months give a mean monthly demand,
banded by the observed spread and nudged by the linear trend.
Expected minutes multiply expected jobs by estimated duration.
"""

from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import NamedTuple

from truemark import records
from truemark.dates import parse_date
from truemark.demand_history import add_months, expected_for, month_start, monthly_history, period
from truemark.errors import ValidationError
from truemark.store import Store
from truemark.validation import optional_text, require_code


class DemandForecast(NamedTuple):
    id: int
    code: str
    generated_on: date
    generated_by: str
    horizon_months: int
    history_months: int
    status: str
    note: str


class ForecastLine(NamedTuple):
    id: int
    forecast_id: int
    procedure_id: int
    period: str
    expected_jobs: Decimal
    low_jobs: Decimal
    high_jobs: Decimal
    expected_minutes: int
    basis_jobs: int


COLUMNS = "id, code, generated_on, generated_by, horizon_months, history_months, status, note"
LINE_COLUMNS = (
    "id, forecast_id, procedure_id, period, expected_jobs, low_jobs, high_jobs, "
    "expected_minutes, basis_jobs"
)


def generate_forecast(
    store: Store,
    *,
    actor: str,
    code: str,
    generated_on: str,
    horizon_months: int = 6,
    history_months: int = 12,
    note: str | None = None,
) -> DemandForecast:
    cleaned = require_code("code", code)
    day = parse_date("generated_on", generated_on)
    if not 1 <= horizon_months <= 24:
        raise ValidationError("horizon_months must be between 1 and 24")
    if not 1 <= history_months <= 36:
        raise ValidationError("history_months must be between 1 and 36")
    procedures = store.query_all(
        "SELECT id, estimated_minutes FROM procedures WHERE active = 1 ORDER BY code", ()
    )
    if not procedures:
        raise ValidationError("no active procedures to forecast")
    with store.mutation(actor) as actor:
        forecast_id = records.create_coded(
            store,
            actor,
            "demand_forecasts",
            "demand forecast",
            "demand_forecast",
            cleaned,
            {
                "generated_on": day.isoformat(),
                "generated_by": actor,
                "horizon_months": horizon_months,
                "history_months": history_months,
                "note": optional_text("note", note),
            },
            audit_action="demand_forecast.generate",
        )
        first = add_months(month_start(day), 1)
        for procedure in procedures:
            counts = monthly_history(
                store, int(procedure["id"]), as_of=day, history_months=history_months
            )
            minutes = int(procedure["estimated_minutes"])
            for offset in range(horizon_months):
                expected, low, high = expected_for(counts, months_ahead=offset + 1)
                records.insert_fields(
                    store,
                    "demand_forecast_lines",
                    {
                        "forecast_id": forecast_id,
                        "procedure_id": int(procedure["id"]),
                        "period": period(add_months(first, offset)),
                        "expected_jobs": str(expected),
                        "low_jobs": str(low),
                        "high_jobs": str(high),
                        "expected_minutes": int(
                            (expected * minutes).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
                        ),
                        "basis_jobs": sum(counts),
                    },
                )
    return get_forecast(store, forecast_id)


def get_forecast(store: Store, forecast_id: int) -> DemandForecast:
    return records.get_record(
        store, DemandForecast, "demand_forecasts", COLUMNS, forecast_id, "demand forecast"
    )
