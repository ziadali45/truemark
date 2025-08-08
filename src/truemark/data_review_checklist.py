"""The reviewer's checklist, computed from the job's real data.

Nothing here is a tick-box the reviewer asserts: each line is
derived at the moment it is asked for, from the measurement points,
the assigned reference standard and the open nonconformances. That
matters twice — approval refuses while any line fails, and the
completion gate re-runs the same computation, so editing readings
after an approval cannot smuggle incomplete data past the checker.
"""

from datetime import date
from typing import NamedTuple

from truemark.data_reviews import get_review
from truemark.errors import ExpiredStandardError
from truemark.jobs import get_job
from truemark.measurements import list_points
from truemark.records import count_where
from truemark.standards import get_standard, require_usable_standard
from truemark.store import Store


class ReviewChecklist(NamedTuple):
    """One computed pass over everything approval depends on."""

    review_id: int
    job_id: int
    job_code: str
    points_total: int
    points_measured: int
    points_complete: bool
    uncertainty_present: bool
    standard_code: str
    standard_valid: bool
    technician_assigned: bool
    open_nonconformances: int
    open_major_findings: int
    ready: bool
    problems: str


def review_checklist(store: Store, review_id: int, *, on: date | None = None) -> ReviewChecklist:
    """Evaluate every approval precondition for one review.

    ``on`` is the day the standard must have been usable; it
    defaults to the submission date and approval passes its own
    decision date, so a standard expiring mid-review is caught.
    """
    review = get_review(store, review_id)
    job = get_job(store, review.job_id)
    points = list_points(store, job.id)
    measured = sum(1 for p in points if p.as_found is not None and p.as_left is not None)
    points_complete = bool(points) and measured == len(points)
    uncertainty_present = bool(points) and all(p.uncertainty > 0 for p in points)
    standard_code, standard_valid = _standard_state(
        store, job.standard_id, on or review.submitted_on
    )
    open_nc = count_where(
        store,
        "SELECT COUNT(*) FROM nonconformances WHERE job_id = ? AND status = 'open'",
        (job.id,),
    )
    open_major = count_where(
        store,
        "SELECT COUNT(*) FROM data_review_findings WHERE review_id = ?"
        " AND severity = 'major' AND resolved_on IS NULL",
        (review_id,),
    )
    problems = _problems(
        points_total=len(points),
        measured=measured,
        uncertainty_present=uncertainty_present,
        standard_code=standard_code,
        standard_valid=standard_valid,
        technician_assigned=job.technician_id is not None,
        open_nc=open_nc,
        open_major=open_major,
    )
    return ReviewChecklist(
        review_id=review_id,
        job_id=job.id,
        job_code=job.code,
        points_total=len(points),
        points_measured=measured,
        points_complete=points_complete,
        uncertainty_present=uncertainty_present,
        standard_code=standard_code,
        standard_valid=standard_valid,
        technician_assigned=job.technician_id is not None,
        open_nonconformances=open_nc,
        open_major_findings=open_major,
        ready=not problems,
        problems="; ".join(problems),
    )


def _standard_state(store: Store, standard_id: int | None, on: date) -> tuple[str, bool]:
    """(code, usable-on-the-day); an unassigned standard is invalid."""
    if standard_id is None:
        return "", False
    code = get_standard(store, standard_id).code
    try:
        require_usable_standard(store, standard_id, on=on)
    except ExpiredStandardError:
        return code, False
    return code, True


def _problems(
    *,
    points_total: int,
    measured: int,
    uncertainty_present: bool,
    standard_code: str,
    standard_valid: bool,
    technician_assigned: bool,
    open_nc: int,
    open_major: int,
) -> list[str]:
    """Human-readable failures, in the order a reviewer would fix them."""
    problems: list[str] = []
    if points_total == 0:
        problems.append("job has no measurement points")
    elif measured < points_total:
        problems.append(f"{points_total - measured} of {points_total} points lack readings")
    if points_total and not uncertainty_present:
        problems.append("a point carries no positive uncertainty")
    if not standard_code:
        problems.append("no reference standard assigned")
    elif not standard_valid:
        problems.append(f"reference standard {standard_code} was not usable on the day")
    if not technician_assigned:
        problems.append("no technician assigned")
    if open_nc:
        problems.append(f"{open_nc} open nonconformance(s)")
    if open_major:
        problems.append(f"{open_major} unresolved major review finding(s)")
    return problems
