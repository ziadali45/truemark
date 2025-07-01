"""Forecast accuracy against jobs that actually arrived."""

from datetime import date
from decimal import Decimal

from helpers import ACTOR
from test_demand_forecast import seed_history
from truemark.demand_accuracy import accuracy_summary, line_accuracy
from truemark.demand_forecast import generate_forecast
from truemark.jobs import apply_procedure, create_job
from truemark.store import Store


def test_accuracy_scores_only_complete_periods(store: Store) -> None:
    procedure_id = seed_history(store)
    forecast = generate_forecast(
        store,
        actor=ACTOR,
        code="FC-1",
        generated_on="2026-12-16",
        horizon_months=2,
        history_months=2,
    )
    # January actual: 3 jobs (expected 2.50, band 2.00-3.00).
    instrument_row = store.query_one("SELECT id FROM instruments ORDER BY id", ())
    assert instrument_row is not None
    for index in range(3):
        job = create_job(
            store,
            actor=ACTOR,
            code=f"JAN-{index + 1}",
            instrument_id=int(instrument_row["id"]),
            received_on=f"2027-01-{10 + index}",
        )
        apply_procedure(store, actor=ACTOR, job_id=job.id, procedure_id=procedure_id)
    # Mid-January: nothing scored yet.
    assert line_accuracy(store, forecast.id, as_of=date(2027, 1, 20)) == []
    scored = line_accuracy(store, forecast.id, as_of=date(2027, 2, 1))
    assert len(scored) == 1
    assert scored[0].actual_jobs == 3
    assert scored[0].error == Decimal("0.50")
    assert scored[0].within_band
    summary = accuracy_summary(store, forecast.id, as_of=date(2027, 2, 1))
    assert (summary.scored_lines, summary.pending_lines) == (1, 1)
    assert summary.bias == Decimal("0.50")
    assert summary.mean_absolute_error == Decimal("0.50")
    assert summary.coverage_percent == Decimal("100.0")
    empty = accuracy_summary(store, forecast.id, as_of=date(2026, 12, 20))
    assert empty.scored_lines == 0 and empty.coverage_percent == Decimal(0)
