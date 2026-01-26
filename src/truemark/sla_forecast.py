"""Customer SLA breach forecasting from queue and turnaround history.

``sla.breach_forecast`` ranks open jobs by days left to promise.
This module projects when each open job will actually finish: the
customer's own turnaround history (median and p90 of completed
jobs in the last 180 days, falling back to the laboratory-wide
history, then to a stated default) combined with the job's place
in the open queue and the laboratory's recent throughput. A job
whose median projection lands after its promise is critical; one
only the p90 projection misses is on watch. Snapshots freeze a
forecast so its accuracy can be judged once the jobs complete.
"""

import math
from datetime import date, timedelta
from typing import NamedTuple

from truemark import records
from truemark.dates import parse_date
from truemark.store import Store
from truemark.validation import optional_text, require_code

HISTORY_DAYS = 180
THROUGHPUT_DAYS = 90
MIN_HISTORY_JOBS = 3
DEFAULT_MEDIAN_DAYS = 10
DEFAULT_P90_DAYS = 15
RISK_ORDER = {"breached": 0, "critical": 1, "watch": 2, "comfortable": 3, "unpromised": 4}
OPEN_STATUSES = ("received", "scheduled", "in_progress", "on_hold", "awaiting_review")


class TurnaroundBasis(NamedTuple):
    customer_code: str
    completed_jobs: int
    median_days: int
    p90_days: int
    basis: str  # customer, lab or default


class JobProjection(NamedTuple):
    job_id: int
    job_code: str
    customer_code: str
    status: str
    received_on: date
    promised_on: date | None
    queue_position: int
    expected_days: int
    projected_on: date
    projected_p90_on: date
    projected_late_days: int
    risk: str


def _percentile(sorted_days: list[int], fraction: float) -> int:
    """Nearest-rank percentile of a non-empty sorted sample."""
    rank = max(1, math.ceil(fraction * len(sorted_days)))
    return sorted_days[rank - 1]


def _turnaround_history(store: Store, day: date) -> dict[str, list[int]]:
    """Completed turnaround days per customer inside the window."""
    since = (day - timedelta(days=HISTORY_DAYS)).isoformat()
    rows = store.query_all(
        "SELECT c.code AS customer_code,"
        " CAST(julianday(j.completed_on) - julianday(j.received_on) AS INTEGER) AS days"
        " FROM calibration_jobs j"
        " JOIN instruments i ON i.id = j.instrument_id"
        " JOIN customers c ON c.id = i.customer_id"
        " WHERE j.status = 'completed' AND j.completed_on BETWEEN ? AND ?",
        (since, day.isoformat()),
    )
    history: dict[str, list[int]] = {}
    for row in rows:
        history.setdefault(str(row["customer_code"]), []).append(max(0, int(row["days"])))
    return history


def _basis_for(customer_code: str, history: dict[str, list[int]]) -> TurnaroundBasis:
    own = sorted(history.get(customer_code, []))
    if len(own) >= MIN_HISTORY_JOBS:
        return TurnaroundBasis(
            customer_code, len(own), _percentile(own, 0.5), _percentile(own, 0.9), "customer"
        )
    lab = sorted(days for sample in history.values() for days in sample)
    if len(lab) >= MIN_HISTORY_JOBS:
        return TurnaroundBasis(
            customer_code, len(lab), _percentile(lab, 0.5), _percentile(lab, 0.9), "lab"
        )
    return TurnaroundBasis(customer_code, 0, DEFAULT_MEDIAN_DAYS, DEFAULT_P90_DAYS, "default")


def turnaround_basis(store: Store, *, customer_code: str, as_of: str) -> TurnaroundBasis:
    """The history a customer's projections are built on."""
    return _basis_for(customer_code, _turnaround_history(store, parse_date("as_of", as_of)))


def _throughput_per_day(store: Store, day: date) -> float:
    """Completions per day over the throughput window, floored."""
    since = (day - timedelta(days=THROUGHPUT_DAYS)).isoformat()
    row = store.query_one(
        "SELECT COUNT(*) AS done FROM calibration_jobs"
        " WHERE status = 'completed' AND completed_on BETWEEN ? AND ?",
        (since, day.isoformat()),
    )
    done = int(row["done"]) if row is not None else 0
    return max(done / THROUGHPUT_DAYS, 1.0)


def _risk(day: date, promised: date | None, projected: date, projected_p90: date) -> str:
    if promised is None:
        return "unpromised"
    if promised < day:
        return "breached"
    if projected > promised:
        return "critical"
    if projected_p90 > promised or (promised - projected).days <= 2:
        return "watch"
    return "comfortable"


def job_projections(store: Store, *, as_of: str) -> list[JobProjection]:
    """Projected completion for every open job, worst risk first.

    The projection is the later of two honest dates: received plus
    the customer's median turnaround, and today plus the queue
    wait implied by the jobs received earlier at the laboratory's
    recent throughput. The p90 projection swaps in the p90
    turnaround, so watch means "fine on a typical run, late on a
    slow one".
    """
    day = parse_date("as_of", as_of)
    history = _turnaround_history(store, day)
    throughput = _throughput_per_day(store, day)
    placeholders = ", ".join("?" for _ in OPEN_STATUSES)
    rows = store.query_all(
        "SELECT j.id, j.code, j.status, j.received_on, j.promised_on,"
        " c.code AS customer_code"
        " FROM calibration_jobs j"
        " JOIN instruments i ON i.id = j.instrument_id"
        " JOIN customers c ON c.id = i.customer_id"
        f" WHERE j.status IN ({placeholders}) ORDER BY j.received_on, j.code",
        OPEN_STATUSES,
    )
    bases: dict[str, TurnaroundBasis] = {}
    projections: list[JobProjection] = []
    for position, row in enumerate(rows, start=1):
        customer_code = str(row["customer_code"])
        if customer_code not in bases:
            bases[customer_code] = _basis_for(customer_code, history)
        basis = bases[customer_code]
        received = date.fromisoformat(str(row["received_on"]))
        promised = (
            date.fromisoformat(str(row["promised_on"])) if row["promised_on"] is not None else None
        )
        queue_wait = math.ceil((position - 1) / throughput)
        projected = max(received + timedelta(days=basis.median_days), day + timedelta(queue_wait))
        projected_p90 = max(received + timedelta(days=basis.p90_days), day + timedelta(queue_wait))
        projections.append(
            JobProjection(
                job_id=int(row["id"]),
                job_code=str(row["code"]),
                customer_code=customer_code,
                status=str(row["status"]),
                received_on=received,
                promised_on=promised,
                queue_position=position,
                expected_days=basis.median_days,
                projected_on=projected,
                projected_p90_on=projected_p90,
                projected_late_days=max(0, (projected - promised).days) if promised else 0,
                risk=_risk(day, promised, projected, projected_p90),
            )
        )
    return sorted(
        projections,
        key=lambda item: (RISK_ORDER[item.risk], item.promised_on or date.max, item.job_code),
    )


class CustomerRisk(NamedTuple):
    customer_code: str
    open_jobs: int
    breached_jobs: int
    critical_jobs: int
    watch_jobs: int
    worst_risk: str
    earliest_promised_on: date | None
    max_projected_late_days: int


def customer_risk(store: Store, *, as_of: str) -> list[CustomerRisk]:
    """Open-job breach risk rolled up per customer, worst first."""
    grouped: dict[str, list[JobProjection]] = {}
    for projection in job_projections(store, as_of=as_of):
        grouped.setdefault(projection.customer_code, []).append(projection)
    rollup: list[CustomerRisk] = []
    for customer_code, jobs in grouped.items():
        promised = [job.promised_on for job in jobs if job.promised_on is not None]
        rollup.append(
            CustomerRisk(
                customer_code=customer_code,
                open_jobs=len(jobs),
                breached_jobs=sum(1 for job in jobs if job.risk == "breached"),
                critical_jobs=sum(1 for job in jobs if job.risk == "critical"),
                watch_jobs=sum(1 for job in jobs if job.risk == "watch"),
                worst_risk=min(jobs, key=lambda job: RISK_ORDER[job.risk]).risk,
                earliest_promised_on=min(promised) if promised else None,
                max_projected_late_days=max(job.projected_late_days for job in jobs),
            )
        )
    return sorted(
        rollup,
        key=lambda item: (
            RISK_ORDER[item.worst_risk],
            -item.critical_jobs,
            -item.max_projected_late_days,
            item.customer_code,
        ),
    )


class ForecastRun(NamedTuple):
    id: int
    code: str
    as_of: date
    recorded_by: str
    open_jobs: int
    critical_jobs: int
    note: str


class ForecastLine(NamedTuple):
    id: int
    run_id: int
    job_id: int
    customer_code: str
    promised_on: date | None
    projected_on: date
    projected_p90_on: date
    risk: str
    queue_position: int
    expected_days: int


_RUN_COLUMNS = "id, code, as_of, recorded_by, open_jobs, critical_jobs, note"
_LINE_COLUMNS = (
    "id, run_id, job_id, customer_code, promised_on, projected_on,"
    " projected_p90_on, risk, queue_position, expected_days"
)


def record_forecast(
    store: Store, *, actor: str, code: str, as_of: str, note: str | None = None
) -> ForecastRun:
    """Freeze today's projections as a coded, audited snapshot."""
    cleaned = require_code("code", code)
    day = parse_date("as_of", as_of)
    projections = job_projections(store, as_of=as_of)
    critical = sum(1 for item in projections if item.risk in ("breached", "critical"))
    with store.mutation(actor) as actor:
        run_id = records.create_coded(
            store,
            actor,
            "sla_forecast_runs",
            "forecast run",
            "sla_forecast",
            cleaned,
            {
                "as_of": day.isoformat(),
                "recorded_by": actor,
                "open_jobs": len(projections),
                "critical_jobs": critical,
                "note": optional_text("note", note),
            },
        )
        for item in projections:
            records.insert_fields(
                store,
                "sla_forecast_lines",
                {
                    "run_id": run_id,
                    "job_id": item.job_id,
                    "customer_code": item.customer_code,
                    "promised_on": item.promised_on.isoformat() if item.promised_on else None,
                    "projected_on": item.projected_on.isoformat(),
                    "projected_p90_on": item.projected_p90_on.isoformat(),
                    "risk": item.risk,
                    "queue_position": item.queue_position,
                    "expected_days": item.expected_days,
                },
            )
    return get_forecast_run(store, run_id)


def get_forecast_run(store: Store, run_id: int) -> ForecastRun:
    return records.get_record(
        store, ForecastRun, "sla_forecast_runs", _RUN_COLUMNS, run_id, "forecast run"
    )


def list_forecast_runs(
    store: Store, *, limit: int | None = None, offset: int = 0
) -> list[ForecastRun]:
    return records.list_filtered(
        store, ForecastRun, "sla_forecast_runs", _RUN_COLUMNS, [], "as_of, code", (limit, offset)
    )


def forecast_lines(store: Store, run_id: int) -> list[ForecastLine]:
    get_forecast_run(store, run_id)
    return records.list_records(
        store,
        ForecastLine,
        f"SELECT {_LINE_COLUMNS} FROM sla_forecast_lines"
        " WHERE run_id = ? ORDER BY projected_on, job_id",
        (run_id,),
    )


class ForecastAccuracy(NamedTuple):
    run_code: str
    snapshot_jobs: int
    evaluated_jobs: int
    within_two_days: int
    mean_absolute_error_days: str
    projected_breaches: int
    actual_breaches: int
    breaches_caught: int


def forecast_accuracy(store: Store, run_id: int) -> ForecastAccuracy:
    """Judge a frozen forecast against jobs that have since completed.

    Only snapshot lines whose job is now completed are evaluated;
    a projected breach is a critical or breached line with a
    promise, an actual breach is completion after that promise.
    """
    run = get_forecast_run(store, run_id)
    rows = store.query_all(
        "SELECT l.promised_on, l.projected_on, l.risk, j.completed_on"
        " FROM sla_forecast_lines l"
        " JOIN calibration_jobs j ON j.id = l.job_id"
        " WHERE l.run_id = ? AND j.status = 'completed' AND j.completed_on IS NOT NULL",
        (run_id,),
    )
    errors: list[int] = []
    projected_breaches = 0
    actual_breaches = 0
    caught = 0
    for row in rows:
        projected = date.fromisoformat(str(row["projected_on"]))
        completed = date.fromisoformat(str(row["completed_on"]))
        errors.append(abs((completed - projected).days))
        if row["promised_on"] is None:
            continue
        promised = date.fromisoformat(str(row["promised_on"]))
        flagged = str(row["risk"]) in ("breached", "critical")
        late = completed > promised
        projected_breaches += 1 if flagged else 0
        actual_breaches += 1 if late else 0
        caught += 1 if flagged and late else 0
    mean_error = format(round(sum(errors) / len(errors), 1), "f") if errors else "0"
    if mean_error.endswith(".0"):
        mean_error = mean_error[:-2]
    return ForecastAccuracy(
        run_code=run.code,
        snapshot_jobs=run.open_jobs,
        evaluated_jobs=len(rows),
        within_two_days=sum(1 for error in errors if error <= 2),
        mean_absolute_error_days=mean_error,
        projected_breaches=projected_breaches,
        actual_breaches=actual_breaches,
        breaches_caught=caught,
    )
