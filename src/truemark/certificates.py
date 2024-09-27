"""Certificate issuance gate.

A certificate may only be issued for a completed job whose reference
standard was usable on the issue date, with no open nonconformances and at
least one measured point. The result is the guard-banded overall decision;
a fail or indeterminate result is still certifiable (it is the honest
outcome), but an unmeasured job is not.
"""

from datetime import date

from truemark.decisions import overall_decision
from truemark.errors import BlockedError, OpenNonconformanceError
from truemark.jobs import get_job
from truemark.measurements import list_points
from truemark.nonconformances import open_count_for_job
from truemark.specs import Decision, JobStatus
from truemark.standards import require_usable_standard
from truemark.store import Store


def check_issuable(store: Store, job_id: int, *, issued_on: date) -> Decision:
    """Return the overall decision, or raise the specific blocking error."""
    job = get_job(store, job_id)
    if job.status is not JobStatus.COMPLETED:
        raise BlockedError(
            f"job {job.code} is {job.status.value}; only completed jobs can be certified"
        )
    if job.standard_id is None:
        raise BlockedError(f"job {job.code} has no reference standard")
    require_usable_standard(store, job.standard_id, on=issued_on)
    open_count = open_count_for_job(store, job_id)
    if open_count:
        raise OpenNonconformanceError(
            f"job {job.code} has {open_count} open nonconformance(s); "
            "close them before issuing a certificate"
        )
    points = list_points(store, job_id)
    if not points:
        raise BlockedError(f"job {job.code} has no measurement points")
    if all(point.as_found is None and point.as_left is None for point in points):
        raise BlockedError(f"job {job.code} has no recorded readings")
    return overall_decision(points)
