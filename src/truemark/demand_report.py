"""Reading, approving and summarising demand forecasts."""

from decimal import Decimal
from typing import NamedTuple

from truemark import records
from truemark.demand_forecast import (
    COLUMNS,
    LINE_COLUMNS,
    DemandForecast,
    ForecastLine,
    get_forecast,
)
from truemark.errors import BlockedError
from truemark.store import Store


class ForecastSummary(NamedTuple):
    forecast_id: int
    code: str
    status: str
    procedures: int
    periods: int
    expected_jobs: Decimal
    expected_minutes: int
    basis_jobs: int


class PeriodDemand(NamedTuple):
    period: str
    expected_jobs: Decimal
    low_jobs: Decimal
    high_jobs: Decimal
    expected_minutes: int


def list_forecasts(
    store: Store, *, status: str | None = None, limit: int | None = None, offset: int = 0
) -> list[DemandForecast]:
    records.validate_status("demand forecast", status, ("draft", "approved", "superseded"))
    return records.list_filtered(
        store,
        DemandForecast,
        "demand_forecasts",
        COLUMNS,
        [("status", status)],
        "generated_on DESC, code",
        page=(limit, offset),
    )


def forecast_lines(
    store: Store, forecast_id: int, *, procedure_id: int | None = None
) -> list[ForecastLine]:
    get_forecast(store, forecast_id)
    sql = f"SELECT {LINE_COLUMNS} FROM demand_forecast_lines WHERE forecast_id = ?"
    params: list[int] = [forecast_id]
    if procedure_id is not None:
        sql += " AND procedure_id = ?"
        params.append(procedure_id)
    rows = store.query_all(sql + " ORDER BY period, procedure_id", tuple(params))
    return [records.from_row(ForecastLine, row) for row in rows]


def approve_forecast(store: Store, *, actor: str, forecast_id: int) -> DemandForecast:
    forecast = get_forecast(store, forecast_id)
    if forecast.status != "draft":
        raise BlockedError(f"forecast {forecast.code} is {forecast.status}; only draft approves")
    with store.mutation(actor) as actor:
        store.execute("UPDATE demand_forecasts SET status = 'superseded' WHERE status = 'approved'")
        records.update_fields(store, "demand_forecasts", forecast_id, {"status": "approved"})
        records.audit_change(
            store, actor, "demand_forecast.approve", "demand_forecast", forecast_id, forecast.code
        )
    return get_forecast(store, forecast_id)


def forecast_summary(store: Store, forecast_id: int) -> ForecastSummary:
    forecast = get_forecast(store, forecast_id)
    lines = forecast_lines(store, forecast_id)
    return ForecastSummary(
        forecast_id=forecast.id,
        code=forecast.code,
        status=forecast.status,
        procedures=len({line.procedure_id for line in lines}),
        periods=len({line.period for line in lines}),
        expected_jobs=sum((line.expected_jobs for line in lines), Decimal(0)),
        expected_minutes=sum(line.expected_minutes for line in lines),
        basis_jobs=sum(line.basis_jobs for line in lines) // max(1, forecast.horizon_months),
    )


def period_demand(store: Store, forecast_id: int) -> list[PeriodDemand]:
    """Expected demand rolled up by period across procedures."""
    totals: dict[str, PeriodDemand] = {}
    for line in forecast_lines(store, forecast_id):
        current = totals.get(line.period)
        if current is None:
            totals[line.period] = PeriodDemand(
                line.period,
                line.expected_jobs,
                line.low_jobs,
                line.high_jobs,
                line.expected_minutes,
            )
        else:
            totals[line.period] = PeriodDemand(
                line.period,
                current.expected_jobs + line.expected_jobs,
                current.low_jobs + line.low_jobs,
                current.high_jobs + line.high_jobs,
                current.expected_minutes + line.expected_minutes,
            )
    return [totals[key] for key in sorted(totals)]
