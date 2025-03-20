"""Calibration interval adjustment from as-found drift.

If instruments consistently arrive well inside tolerance, the
interval can lengthen; if they arrive near or beyond tolerance,
it must shorten. The recommendation uses the worst as-found
error ratio (error divided by the tolerance on that side)
across recent completed jobs, with exact Decimal arithmetic.
"""

from decimal import Decimal
from typing import NamedTuple

from truemark.instruments import get_instrument
from truemark.store import Store


class IntervalAdvice(NamedTuple):
    instrument_id: int
    instrument_code: str
    current_months: int
    recommended_months: int
    action: str
    jobs_considered: int
    worst_ratio: str
    rationale: str


def _worst_ratio(store: Store, instrument_id: int, jobs: int) -> tuple[Decimal, int]:
    worst = Decimal(0)
    considered_jobs: set[int] = set()
    job_rows = store.query_all(
        "SELECT id FROM calibration_jobs WHERE instrument_id = ?"
        " AND status = 'completed' ORDER BY completed_on DESC LIMIT ?",
        (instrument_id, jobs),
    )
    recent = {int(row["id"]) for row in job_rows}
    point_rows = store.query_all(
        "SELECT p.job_id, p.nominal, p.tolerance_plus, p.tolerance_minus, p.as_found"
        " FROM measurement_points p JOIN calibration_jobs j ON j.id = p.job_id"
        " WHERE j.instrument_id = ? AND p.as_found IS NOT NULL",
        (instrument_id,),
    )
    for row in point_rows:
        if int(row["job_id"]) not in recent:
            continue
        considered_jobs.add(int(row["job_id"]))
        nominal = Decimal(str(row["nominal"]))
        error = Decimal(str(row["as_found"])) - nominal
        tolerance = (
            Decimal(str(row["tolerance_plus"]))
            if error >= 0
            else Decimal(str(row["tolerance_minus"]))
        )
        if tolerance <= 0:
            continue
        ratio = abs(error) / tolerance
        if ratio > worst:
            worst = ratio
    return worst, len(considered_jobs)


def interval_advice(store: Store, instrument_id: int, *, recent_jobs: int = 3) -> IntervalAdvice:
    instrument = get_instrument(store, instrument_id)
    worst, considered = _worst_ratio(store, instrument_id, recent_jobs)
    current = instrument.interval_months
    if considered == 0:
        return IntervalAdvice(
            instrument.id,
            instrument.code,
            current,
            current,
            "keep",
            0,
            "0",
            "no completed jobs with as-found readings yet",
        )
    if worst >= 1:
        recommended = max(1, current // 2)
        action = "shorten"
        rationale = "as-found error reached or exceeded tolerance"
    elif worst >= Decimal("0.8"):
        recommended = max(1, (current * 3) // 4)
        action = "shorten" if recommended < current else "keep"
        rationale = "as-found error within 20% of tolerance"
    elif worst <= Decimal("0.3") and considered >= 2:
        recommended = min(120, (current * 3) // 2)
        action = "extend" if recommended > current else "keep"
        rationale = "as-found error consistently under 30% of tolerance"
    else:
        recommended = current
        action = "keep"
        rationale = "as-found drift is proportionate to the interval"
    return IntervalAdvice(
        instrument.id,
        instrument.code,
        current,
        recommended,
        action,
        considered,
        format(worst.normalize(), "f"),
        rationale,
    )


def fleet_interval_advice(store: Store, *, recent_jobs: int = 3) -> list[IntervalAdvice]:
    rows = store.query_all("SELECT id FROM instruments WHERE status = 'active' ORDER BY code")
    advice = [interval_advice(store, int(row["id"]), recent_jobs=recent_jobs) for row in rows]
    order = {"shorten": 0, "extend": 1, "keep": 2}
    return sorted(advice, key=lambda item: (order[item.action], item.instrument_code))
