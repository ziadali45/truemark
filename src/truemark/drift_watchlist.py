"""Drift summaries per instrument and the lab-wide watchlist.

A summary states the observed drift rate per month, the spread
(mean and standard deviation with 3-sigma control limits), how many
readings fell outside those limits or the tolerance, and — when the
drift heads toward the nearer tolerance limit — how many months
remain before it is predicted to breach.
"""

from datetime import date
from decimal import Decimal

from truemark.drift import DriftReading, DriftSummary, point_history
from truemark.instruments import get_instrument
from truemark.store import Store


def _mean(values: list[Decimal]) -> Decimal:
    return sum(values, Decimal(0)) / len(values)


def _stdev(values: list[Decimal], mean: Decimal) -> Decimal:
    if len(values) < 2:
        return Decimal(0)
    variance = sum(((value - mean) ** 2 for value in values), Decimal(0)) / (len(values) - 1)
    return variance.sqrt()


def _months_between(first: date, last: date) -> Decimal:
    return Decimal((last - first).days) / Decimal("30.4375")


def _months_to_breach(last: DriftReading, rate: Decimal | None) -> Decimal | None:
    if rate is None or rate == 0:
        return None
    if rate > 0:
        headroom = last.tolerance_plus - last.as_found_deviation
    else:
        headroom = last.as_found_deviation + last.tolerance_minus
    if headroom <= 0:
        return Decimal(0)
    return headroom / abs(rate)


def summarise(
    instrument_id: int, instrument_code: str, readings: list[DriftReading]
) -> DriftSummary:
    deviations = [reading.as_found_deviation for reading in readings]
    mean = _mean(deviations)
    stdev = _stdev(deviations, mean)
    first, last = readings[0], readings[-1]
    months = _months_between(first.completed_on, last.completed_on)
    rate = None
    if months > 0 and len(readings) > 1:
        rate = (last.as_found_deviation - first.as_found_deviation) / months
    out_of_control = sum(
        1
        for reading in readings
        if abs(reading.as_found_deviation - mean) > 3 * stdev
        or reading.as_found_deviation > reading.tolerance_plus
        or reading.as_found_deviation < -reading.tolerance_minus
    )
    return DriftSummary(
        instrument_id=instrument_id,
        instrument_code=instrument_code,
        label=first.label,
        nominal=first.nominal,
        unit=first.unit,
        readings=len(readings),
        first_on=first.completed_on,
        last_on=last.completed_on,
        first_deviation=first.as_found_deviation,
        last_deviation=last.as_found_deviation,
        drift_per_month=rate,
        mean_deviation=mean,
        stdev_deviation=stdev,
        out_of_control=out_of_control,
        months_to_breach=_months_to_breach(last, rate),
    )


def instrument_drift(store: Store, instrument_id: int) -> list[DriftSummary]:
    """One drift summary per point label of the instrument."""
    instrument = get_instrument(store, instrument_id)
    by_label: dict[str, list[DriftReading]] = {}
    for reading in point_history(store, instrument_id):
        by_label.setdefault(reading.label, []).append(reading)
    return [
        summarise(instrument_id, instrument.code, by_label[label]) for label in sorted(by_label)
    ]


def drift_watchlist(store: Store, *, min_readings: int = 2) -> list[DriftSummary]:
    """Every instrument point with history, soonest breach first."""
    rows = store.query_all(
        "SELECT DISTINCT j.instrument_id AS instrument_id FROM calibration_jobs j"
        " WHERE j.status = 'completed'"
    )
    summaries: list[DriftSummary] = []
    for row in rows:
        summaries.extend(
            summary
            for summary in instrument_drift(store, int(row["instrument_id"]))
            if summary.readings >= min_readings
        )
    return sorted(
        summaries,
        key=lambda s: (s.months_to_breach is None, s.months_to_breach or Decimal(0)),
    )
