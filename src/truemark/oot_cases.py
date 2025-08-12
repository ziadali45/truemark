"""Out-of-tolerance (OOT) impact cases from as-found readings.

When an instrument arrives reading outside its tolerance band, the
results issued since its previous calibration are suspect: it may
have drifted at any point in that window. A case freezes what was
measured on arrival — which points failed, by how much relative to
the tolerance on the violated side — and carries the assessment,
risk decision, customer notification and actions until closure. The
reading itself decides OOT (simple acceptance against the band);
uncertainty belongs to the pass/fail rule, not to arrival condition.
"""

from datetime import date, timedelta
from decimal import Decimal
from typing import NamedTuple

from truemark.dates import parse_date
from truemark.errors import ConflictError, ValidationError
from truemark.jobs import get_job
from truemark.measurements import list_points
from truemark.records import create_coded, get_record, list_filtered, validate_status
from truemark.store import Store
from truemark.validation import decimal_text, optional_choice, require_code, require_positive_int

SEVERITIES = ("marginal", "major", "critical")
DECISIONS = ("no_impact", "notify_customer", "recall_certificates", "repeat_calibration")
NOTIFY_CHANNELS = ("email", "phone", "letter", "portal", "in_person")
# Decisions that oblige telling the customer before the case closes.
NOTIFYING_DECISIONS = ("notify_customer", "recall_certificates", "repeat_calibration")


class OotCase(NamedTuple):
    id: int
    code: str
    job_id: int
    instrument_id: int
    status: str
    severity: str
    worst_ratio: Decimal
    failed_points: int
    window_start: date
    opened_by: str
    opened_on: date
    decision: str = ""
    decided_by: str = ""
    decided_on: date | None = None
    decision_note: str = ""
    notified_by: str = ""
    notified_on: date | None = None
    notify_channel: str = ""
    nonconformance_id: int | None = None
    closed_by: str = ""
    closed_on: date | None = None
    closure_note: str = ""


class FailedPoint(NamedTuple):
    label: str
    unit: str
    nominal: Decimal
    as_found: Decimal
    deviation: Decimal
    tolerance: Decimal
    ratio: Decimal
    excess: Decimal


def severity_for_ratio(ratio: Decimal) -> str:
    """Band the worst deviation ratio: how far past the limit, scaled.

    A ratio of 1.0 sits exactly on the limit and is not OOT at all;
    up to a quarter of the tolerance beyond it is marginal, up to a
    whole extra tolerance is major, and anything further is critical
    because the instrument was plainly not measuring what it claimed.
    """
    if ratio <= 1:
        raise ValidationError(f"ratio {ratio} is within tolerance, not out of tolerance")
    if ratio <= Decimal("1.25"):
        return "marginal"
    return "major" if ratio <= 2 else "critical"


def failed_points(store: Store, job_id: int) -> list[FailedPoint]:
    """As-found points outside their band, worst ratio first."""
    failures: list[FailedPoint] = []
    for point in list_points(store, job_id):
        if point.as_found is None:
            continue
        deviation = point.as_found - point.nominal
        side = point.tolerance_plus if deviation > 0 else point.tolerance_minus
        if abs(deviation) <= side:
            continue
        failures.append(
            FailedPoint(
                label=point.label,
                unit=point.unit,
                nominal=point.nominal,
                as_found=point.as_found,
                deviation=deviation,
                tolerance=side,
                ratio=abs(deviation) / side,
                excess=abs(deviation) - side,
            )
        )
    return sorted(failures, key=lambda failure: failure.ratio, reverse=True)


COLUMNS = (
    "id, code, job_id, instrument_id, status, severity, worst_ratio, failed_points, "
    "window_start, opened_by, opened_on, decision, decided_by, decided_on, decision_note, "
    "notified_by, notified_on, notify_channel, nonconformance_id, closed_by, closed_on, "
    "closure_note"
)


def _window_start(store: Store, instrument_id: int, job_id: int, opened: date) -> date:
    """Previous completed calibration of this instrument, else a year back."""
    row = store.query_one(
        "SELECT MAX(completed_on) AS last_done FROM calibration_jobs "
        "WHERE instrument_id = ? AND id != ? AND completed_on IS NOT NULL "
        "AND completed_on <= ?",
        (instrument_id, job_id, opened.isoformat()),
    )
    if row is not None and row["last_done"]:
        return date.fromisoformat(str(row["last_done"]))
    return opened - timedelta(days=365)


def open_case(
    store: Store,
    *,
    actor: str,
    code: str,
    job_id: int,
    opened_on: str,
    lookback_days: int | None = None,
) -> OotCase:
    """Open a case from a job's failed as-found points, refusing clean jobs.

    Severity and the failed-point count are computed from the stored
    readings, never typed in. The impact window starts at the
    instrument's previous completed calibration unless an explicit
    lookback in days overrides it. One open case per job: a second
    would split the assessment of the same arrival condition.
    """
    cleaned = require_code("code", code)
    opened = parse_date("opened_on", opened_on)
    if lookback_days is not None:
        require_positive_int("lookback_days", lookback_days, maximum=3650)
    with store.mutation(actor) as actor:
        job = get_job(store, job_id)
        if opened < job.received_on:
            raise ValidationError(f"opened_on {opened} is before job received_on {job.received_on}")
        failures = failed_points(store, job_id)
        if not failures:
            raise ValidationError(f"job {job.code} has no out-of-tolerance as-found points")
        clash = store.query_one(
            "SELECT code FROM oot_cases WHERE job_id = ? AND status = 'open'", (job_id,)
        )
        if clash is not None:
            raise ConflictError(f"job {job.code} already has open OOT case {clash['code']}")
        worst = failures[0]
        window = (
            opened - timedelta(days=lookback_days)
            if lookback_days is not None
            else _window_start(store, job.instrument_id, job_id, opened)
        )
        case_id = create_coded(
            store,
            actor,
            "oot_cases",
            "OOT case",
            "oot_case",
            cleaned,
            {
                "job_id": job_id,
                "instrument_id": job.instrument_id,
                "severity": severity_for_ratio(worst.ratio),
                "worst_ratio": decimal_text(worst.ratio.quantize(Decimal("0.0001"))),
                "failed_points": len(failures),
                "window_start": window.isoformat(),
                "opened_by": actor,
                "opened_on": opened.isoformat(),
            },
            audit_action="oot.open",
            audit_detail=f"{cleaned}:{job.code}:{severity_for_ratio(worst.ratio)}",
        )
    return get_case(store, case_id)


def get_case(store: Store, case_id: int) -> OotCase:
    return get_record(store, OotCase, "oot_cases", COLUMNS, case_id, "OOT case")


def list_cases(
    store: Store,
    *,
    status: str | None = None,
    severity: str | None = None,
    job_id: int | None = None,
    limit: int | None = None,
    offset: int = 0,
) -> list[OotCase]:
    validate_status("OOT case", status, ("open", "closed"))
    return list_filtered(
        store,
        OotCase,
        "oot_cases",
        COLUMNS,
        [
            ("status", status),
            ("severity", optional_choice("severity", severity, SEVERITIES)),
            ("job_id", job_id),
        ],
        "opened_on, code",
        page=(limit, offset),
    )
