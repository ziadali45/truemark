"""Equipment calibration history analytics across the fleet.

The timeline answers what happened to one instrument; this
module answers what the history means. Per instrument: how
often it actually comes back against its stated interval, how
its certificates split between pass and fail, and whether
jobs finish by their promised date. Across the fleet: how
much equipment is overdue or due inside the reminder
horizons, which instrument types carry the overdue load, and
where the longest silent gaps between calibrations hide.

Averages are reported with their counts, never alone: a mean
interval from two calibrations is a different claim from one
built on twenty, and the reader deserves to see which. Pass
rates count current and superseded certificates alike —
an amended certificate still records a measurement outcome —
but void certificates are excluded, because a voided result
was never a verdict on the instrument.

These analytics read history; they never rewrite it. An
instrument whose mean gap embarrasses its interval needs an
interval review or a recall conversation, not an edited
record. The numbers here are the evidence for that review,
stated as of a date so last quarter's position can be
replayed exactly when management asks why it moved.
"""

from datetime import date
from itertools import pairwise
from typing import NamedTuple

from truemark.dates import parse_date
from truemark.errors import ValidationError
from truemark.instruments import get_instrument
from truemark.store import Store


class InstrumentStats(NamedTuple):
    instrument_id: int
    code: str
    instrument_type: str
    status: str
    jobs_total: int
    jobs_completed: int
    certificates: int
    passed: int
    failed: int
    pass_rate_pct: int | None
    mean_gap_days: int | None
    longest_gap_days: int | None
    on_time_pct: int | None
    last_calibrated_on: date | None
    next_due_on: date | None
    days_to_due: int | None


def _completion_days(store: Store, instrument_id: int) -> list[date]:
    rows = store.query_all(
        "SELECT completed_on FROM calibration_jobs"
        " WHERE instrument_id = ? AND completed_on IS NOT NULL"
        " ORDER BY completed_on, id",
        (instrument_id,),
    )
    return [date.fromisoformat(str(row["completed_on"])) for row in rows]


def _gaps(days: list[date]) -> list[int]:
    return [(later - earlier).days for earlier, later in pairwise(days)]


def _result_counts(store: Store, where: str, params: tuple[object, ...]) -> tuple[int, int, int]:
    """(total, passed, failed) for non-void certificates matching a filter."""
    row = store.query_one(
        "SELECT COUNT(*) AS total,"
        " SUM(CASE WHEN c.result = 'pass' THEN 1 ELSE 0 END) AS passed,"
        " SUM(CASE WHEN c.result = 'fail' THEN 1 ELSE 0 END) AS failed"
        f" FROM certificates c {where}",
        params,
    )
    if row is None:
        return 0, 0, 0
    return int(row["total"]), int(row["passed"] or 0), int(row["failed"] or 0)


def _pass_rate(passed: int, failed: int) -> int | None:
    decided = passed + failed
    return (100 * passed // decided) if decided else None


def instrument_stats(store: Store, instrument_id: int, *, as_of: str) -> InstrumentStats:
    """History position for one instrument as of a date.

    Read the mean gap against the stated interval: an
    instrument on a twelve-month interval whose mean gap is
    five hundred days is not being calibrated annually,
    whatever the register claims. The longest gap names the
    worst silence, which is where an assessor will dig. The
    on-time percentage only counts jobs that carried a
    promised date, so unpromised work cannot dilute it.
    """
    on = parse_date("as_of", as_of)
    instrument = get_instrument(store, instrument_id)
    job_row = store.query_one(
        "SELECT COUNT(*) AS total,"
        " SUM(CASE WHEN completed_on IS NOT NULL THEN 1 ELSE 0 END) AS completed,"
        " SUM(CASE WHEN completed_on IS NOT NULL AND promised_on IS NOT NULL"
        " AND completed_on <= promised_on THEN 1 ELSE 0 END) AS on_time,"
        " SUM(CASE WHEN completed_on IS NOT NULL AND promised_on IS NOT NULL"
        " THEN 1 ELSE 0 END) AS promised"
        " FROM calibration_jobs WHERE instrument_id = ?",
        (instrument_id,),
    )
    certificates, passed, failed = _result_counts(
        store,
        "JOIN calibration_jobs j ON j.id = c.job_id"
        " WHERE j.instrument_id = ? AND c.status != 'void'",
        (instrument_id,),
    )
    gaps = _gaps(_completion_days(store, instrument_id))
    promised = int(job_row["promised"] or 0) if job_row is not None else 0
    on_time = int(job_row["on_time"] or 0) if job_row is not None else 0
    return InstrumentStats(
        instrument_id=instrument.id,
        code=instrument.code,
        instrument_type=instrument.instrument_type,
        status=instrument.status.value,
        jobs_total=int(job_row["total"]) if job_row is not None else 0,
        jobs_completed=int(job_row["completed"] or 0) if job_row is not None else 0,
        certificates=certificates,
        passed=passed,
        failed=failed,
        pass_rate_pct=_pass_rate(passed, failed),
        mean_gap_days=(sum(gaps) // len(gaps)) if gaps else None,
        longest_gap_days=max(gaps) if gaps else None,
        on_time_pct=(100 * on_time // promised) if promised else None,
        last_calibrated_on=instrument.last_calibrated_on,
        next_due_on=instrument.next_due_on,
        days_to_due=(instrument.next_due_on - on).days if instrument.next_due_on else None,
    )


class FleetSummary(NamedTuple):
    as_of: date
    instruments_active: int
    instruments_retired: int
    overdue: int
    due_30_days: int
    due_90_days: int
    never_calibrated: int
    certificates: int
    pass_rate_pct: int | None


class DueRisk(NamedTuple):
    instrument_id: int
    code: str
    instrument_type: str
    next_due_on: date
    days_to_due: int
    interval_months: int


def fleet_summary(store: Store, *, as_of: str) -> FleetSummary:
    """Fleet totals: overdue load, reminder horizons, pass rate.

    Never-calibrated instruments are counted separately from
    overdue ones: an instrument with no calibration on record
    is a register problem, while an overdue one is a scheduling
    problem, and the fixes belong to different owners.
    """
    on = parse_date("as_of", as_of)
    rows = store.query_all("SELECT status, last_calibrated_on, next_due_on FROM instruments")
    active = [row for row in rows if str(row["status"]) == "active"]

    def due_within(days: int) -> int:
        return sum(
            1
            for row in active
            if row["next_due_on"] is not None
            and 0 <= (date.fromisoformat(str(row["next_due_on"])) - on).days <= days
        )

    certificates, passed, failed = _result_counts(store, "WHERE c.status != 'void'", ())
    return FleetSummary(
        as_of=on,
        instruments_active=len(active),
        instruments_retired=len(rows) - len(active),
        overdue=sum(
            1
            for row in active
            if row["next_due_on"] is not None and date.fromisoformat(str(row["next_due_on"])) < on
        ),
        due_30_days=due_within(30),
        due_90_days=due_within(90),
        never_calibrated=sum(1 for row in active if row["last_calibrated_on"] is None),
        certificates=certificates,
        pass_rate_pct=_pass_rate(passed, failed),
    )


def due_risk(store: Store, *, as_of: str, within_days: int = 90) -> list[DueRisk]:
    """Active instruments overdue or due inside the window, soonest first.

    Overdue rows lead because their days-to-due is negative;
    the same list doubles as the reminder queue when filtered
    to the coming month. Retired instruments never appear: a
    retired gauge cannot become overdue, however old its last
    certificate looks, and chasing it wastes the reminder run.
    Instruments with no due date on record are excluded here
    and counted in the fleet summary instead, where the
    register problem is visible beside the scheduling one.
    """
    on = parse_date("as_of", as_of)
    if isinstance(within_days, bool) or not isinstance(within_days, int) or within_days < 0:
        raise ValidationError(f"within_days must not be negative, got {within_days!r}")
    rows = store.query_all(
        "SELECT id, code, instrument_type, next_due_on, interval_months"
        " FROM instruments WHERE status = 'active' AND next_due_on IS NOT NULL"
        " ORDER BY next_due_on, code"
    )
    risk: list[DueRisk] = []
    for row in rows:
        due = date.fromisoformat(str(row["next_due_on"]))
        days = (due - on).days
        if days <= within_days:
            risk.append(
                DueRisk(
                    instrument_id=int(row["id"]),
                    code=str(row["code"]),
                    instrument_type=str(row["instrument_type"]),
                    next_due_on=due,
                    days_to_due=days,
                    interval_months=int(row["interval_months"]),
                )
            )
    return risk


class GapLeader(NamedTuple):
    instrument_id: int
    code: str
    instrument_type: str
    calibrations: int
    longest_gap_days: int
    mean_gap_days: int
    interval_months: int


class ResultMix(NamedTuple):
    start: date
    end: date
    certificates: int
    passed: int
    failed: int
    indeterminate: int
    pass_rate_pct: int | None


def gap_leaders(store: Store, *, limit: int = 20) -> list[GapLeader]:
    """Instruments with the longest silence between calibrations.

    Single-calibration instruments stay out: they are a
    due-date question, not a gap question.
    """
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 500:
        raise ValidationError(f"limit must be between 1 and 500, got {limit!r}")
    rows = store.query_all(
        "SELECT id, code, instrument_type, interval_months FROM instruments"
        " WHERE status = 'active' ORDER BY code"
    )
    leaders: list[GapLeader] = []
    for row in rows:
        days = _completion_days(store, int(row["id"]))
        gaps = _gaps(days)
        if not gaps:
            continue
        leaders.append(
            GapLeader(
                instrument_id=int(row["id"]),
                code=str(row["code"]),
                instrument_type=str(row["instrument_type"]),
                calibrations=len(days),
                longest_gap_days=max(gaps),
                mean_gap_days=sum(gaps) // len(gaps),
                interval_months=int(row["interval_months"]),
            )
        )
    ranked = sorted(leaders, key=lambda row: (-row.longest_gap_days, row.code))
    return ranked[:limit]


def result_mix(store: Store, *, start: str, end: str) -> ResultMix:
    """Certificate outcomes issued inside a period, void excluded.

    Indeterminate outcomes are counted beside pass and fail,
    never folded into either: a rising indeterminate share is
    an uncertainty problem, while a rising fail share is an
    equipment problem, and the fixes are entirely different.
    The pass rate therefore divides by decided outcomes only.
    """
    first = parse_date("start", start)
    last = parse_date("end", end)
    if last < first:
        raise ValidationError(f"end {last} precedes start {first}")
    row = store.query_one(
        "SELECT COUNT(*) AS total,"
        " SUM(CASE WHEN result = 'pass' THEN 1 ELSE 0 END) AS passed,"
        " SUM(CASE WHEN result = 'fail' THEN 1 ELSE 0 END) AS failed,"
        " SUM(CASE WHEN result = 'indeterminate' THEN 1 ELSE 0 END) AS indeterminate"
        " FROM certificates WHERE status != 'void' AND issued_on BETWEEN ? AND ?",
        (first.isoformat(), last.isoformat()),
    )
    passed = int(row["passed"] or 0) if row is not None else 0
    failed = int(row["failed"] or 0) if row is not None else 0
    return ResultMix(
        start=first,
        end=last,
        certificates=int(row["total"]) if row is not None else 0,
        passed=passed,
        failed=failed,
        indeterminate=int(row["indeterminate"] or 0) if row is not None else 0,
        pass_rate_pct=_pass_rate(passed, failed),
    )


class TypeSummary(NamedTuple):
    instrument_type: str
    instruments: int
    overdue: int
    never_calibrated: int
    certificates: int
    pass_rate_pct: int | None


def type_summary(store: Store, *, as_of: str) -> list[TypeSummary]:
    """Overdue load and pass rate by instrument type, busiest type first.

    Type is where fleet policy lives: if micrometers carry
    the overdue load while calipers stay current, the answer
    is bench capacity or interval policy for micrometers, not
    a general reminder campaign. Never-calibrated counts ride
    along so a type full of unregistered history is visible
    before its first assessor question arrives.
    """
    on = parse_date("as_of", as_of)
    rows = store.query_all(
        "SELECT i.instrument_type AS kind, COUNT(DISTINCT i.id) AS instruments,"
        " SUM(CASE WHEN i.next_due_on IS NOT NULL AND i.next_due_on < ?"
        " THEN 1 ELSE 0 END) AS overdue,"
        " SUM(CASE WHEN i.last_calibrated_on IS NULL THEN 1 ELSE 0 END) AS never_done"
        " FROM instruments i WHERE i.status = 'active'"
        " GROUP BY i.instrument_type ORDER BY instruments DESC, kind",
        (on.isoformat(),),
    )
    summaries: list[TypeSummary] = []
    for row in rows:
        certificates, passed, failed = _result_counts(
            store,
            "JOIN calibration_jobs j ON j.id = c.job_id"
            " JOIN instruments i ON i.id = j.instrument_id"
            " WHERE i.instrument_type = ? AND c.status != 'void'",
            (str(row["kind"]),),
        )
        summaries.append(
            TypeSummary(
                instrument_type=str(row["kind"]),
                instruments=int(row["instruments"]),
                overdue=int(row["overdue"] or 0),
                never_calibrated=int(row["never_done"] or 0),
                certificates=certificates,
                pass_rate_pct=_pass_rate(passed, failed),
            )
        )
    return summaries
