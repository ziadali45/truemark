"""Equipment risk scoring and the review queue.

The score blends consequence (criticality class) with exposure:
overdue calibration, interval length, usage, failed certificates,
open nonconformances and as-found drift. Every point is explained
in the factor list; unassessed instruments score standard-plus.
"""

from datetime import date, timedelta
from typing import NamedTuple

from truemark.instrument_criticality import CLASS_WEIGHT, get_criticality
from truemark.instruments import get_instrument, list_instruments
from truemark.intervals import interval_advice
from truemark.specs import Instrument
from truemark.store import Store

UNASSESSED_WEIGHT = 20


class RiskRow(NamedTuple):
    instrument_id: int
    instrument_code: str
    criticality_class: str
    score: int
    band: str
    next_due_on: date | None
    overdue_days: int
    jobs_last_year: int
    open_nonconformances: int
    failed_certificates: int
    review_due_on: date | None
    review_overdue: bool
    factors: str


def _band(score: int) -> str:
    for threshold, band in ((70, "critical"), (50, "high"), (30, "medium")):
        if score >= threshold:
            return band
    return "low"


def _count(store: Store, sql: str, params: tuple[object, ...]) -> int:
    row = store.query_one(sql, params)
    return int(row["n"]) if row is not None else 0


def _history(store: Store, instrument: Instrument, *, as_of: date) -> tuple[int, int, int]:
    since = (as_of - timedelta(days=365)).isoformat()
    jobs = _count(
        store,
        "SELECT COUNT(*) AS n FROM calibration_jobs WHERE instrument_id = ? AND received_on >= ?",
        (instrument.id, since),
    )
    open_ncs = _count(
        store,
        "SELECT COUNT(*) AS n FROM nonconformances nc"
        " JOIN calibration_jobs j ON j.id = nc.job_id"
        " WHERE j.instrument_id = ? AND nc.status = 'open'",
        (instrument.id,),
    )
    failed = _count(
        store,
        "SELECT COUNT(*) AS n FROM certificates c"
        " JOIN calibration_jobs j ON j.id = c.job_id"
        " WHERE j.instrument_id = ? AND c.result = 'fail'",
        (instrument.id,),
    )
    return jobs, open_ncs, failed


def risk_row(store: Store, instrument: Instrument, *, as_of: date) -> RiskRow:
    assessment = get_criticality(store, instrument.id)
    factors: list[str] = []
    if assessment is None:
        score = UNASSESSED_WEIGHT
        factors.append(f"unassessed criticality +{UNASSESSED_WEIGHT}")
        criticality_class = "unassessed"
    else:
        score = CLASS_WEIGHT[assessment.criticality_class]
        factors.append(f"{assessment.criticality_class} criticality +{score}")
        criticality_class = assessment.criticality_class
    overdue_days = 0
    if instrument.next_due_on is None:
        score += 10
        factors.append("never calibrated +10")
    elif instrument.next_due_on < as_of:
        overdue_days = (as_of - instrument.next_due_on).days
        points = min(25, 5 + overdue_days // 30 * 5)
        score += points
        factors.append(f"{overdue_days}d overdue +{points}")
    if instrument.interval_months <= 6:
        score += 8
        factors.append(f"short {instrument.interval_months}-month interval +8")
    elif instrument.interval_months <= 12:
        score += 4
        factors.append(f"{instrument.interval_months}-month interval +4")
    jobs, open_ncs, failed = _history(store, instrument, as_of=as_of)
    if jobs >= 12:
        score += 10
        factors.append(f"heavy use ({jobs} jobs/yr) +10")
    elif jobs >= 4:
        score += 5
        factors.append(f"regular use ({jobs} jobs/yr) +5")
    if open_ncs:
        points = min(15, open_ncs * 5)
        score += points
        factors.append(f"{open_ncs} open nonconformance(s) +{points}")
    if failed:
        points = min(10, failed * 5)
        score += points
        factors.append(f"{failed} failed certificate(s) +{points}")
    if interval_advice(store, instrument.id).action == "shorten":
        score += 10
        factors.append("as-found drift advises shorter interval +10")
    review_due = assessment.review_due_on if assessment else None
    return RiskRow(
        instrument_id=instrument.id,
        instrument_code=instrument.code,
        criticality_class=criticality_class,
        score=min(100, score),
        band=_band(min(100, score)),
        next_due_on=instrument.next_due_on,
        overdue_days=overdue_days,
        jobs_last_year=jobs,
        open_nonconformances=open_ncs,
        failed_certificates=failed,
        review_due_on=review_due,
        review_overdue=review_due is not None and review_due <= as_of,
        factors="; ".join(factors),
    )


def instrument_risk(store: Store, instrument_id: int, *, as_of: date) -> RiskRow:
    return risk_row(store, get_instrument(store, instrument_id), as_of=as_of)


def review_queue(
    store: Store, *, as_of: date, minimum_score: int = 0, limit: int | None = None
) -> list[RiskRow]:
    """Active instruments by descending risk, code as tiebreak."""
    rows = [risk_row(store, item, as_of=as_of) for item in list_instruments(store)]
    ranked = sorted(
        (row for row in rows if row.score >= minimum_score),
        key=lambda row: (-row.score, row.instrument_code),
    )
    return ranked[:limit] if limit is not None else ranked
