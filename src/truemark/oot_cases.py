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

from datetime import date
from decimal import Decimal
from typing import NamedTuple

from truemark.errors import ValidationError
from truemark.measurements import list_points
from truemark.store import Store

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
