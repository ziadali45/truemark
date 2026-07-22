"""Job lifecycle transitions and decision-rule changes.

Split from jobs.py at the state-machine seam: creation, assignment
and procedure application stay in jobs.py; moving a job between
states (with its completion gates) lives here.
"""

from datetime import date

from truemark.checklists_report import require_checklists_complete
from truemark.data_review_checklist import review_checklist
from truemark.data_reviews import latest_review
from truemark.dates import optional_date
from truemark.decisions import DecisionRule, parse_decision_rule
from truemark.environment_limits import assess
from truemark.errors import BlockedError, ConflictError, InvalidTransitionError, ValidationError
from truemark.jobs import TRANSITIONS, get_job, require_competency
from truemark.outlier_review import require_no_open_reviews
from truemark.procedures import get_procedure
from truemark.records import audit_change, update_fields
from truemark.specs import CalibrationJob, JobStatus
from truemark.standards import require_usable_standard
from truemark.store import Store
from truemark.validation import parse_enum


def transition_job(
    store: Store,
    *,
    actor: str,
    job_id: int,
    target: JobStatus,
    on: date | None = None,
) -> CalibrationJob:
    with store.mutation(actor) as actor:
        job = get_job(store, job_id)
        allowed = TRANSITIONS[job.status]
        if target not in allowed:
            names = ", ".join(sorted(s.value for s in allowed)) or "none (terminal)"
            raise InvalidTransitionError(
                f"job {job.code} cannot move from {job.status.value} to {target.value}; "
                f"allowed: {names}"
            )
        completed_on: str | None = None
        env_note = ""
        if target is JobStatus.COMPLETED:
            if job.technician_id is None:
                raise InvalidTransitionError(
                    f"job {job.code} has no technician; assign one before completing"
                )
            if job.standard_id is None:
                raise InvalidTransitionError(
                    f"job {job.code} has no reference standard; assign one before completing"
                )
            completion_day = on or job.received_on
            if completion_day < job.received_on:
                raise ValidationError(
                    f"completed_on {completion_day} is before received_on {job.received_on}"
                )
            require_competency(store, job, job.technician_id)
            require_usable_standard(store, job.standard_id, on=completion_day)
            require_no_open_reviews(store, job)
            env_note = _environment_gate(store, job, completion_day)
            env_note += _data_review_gate(store, job, completion_day)
            env_note += require_checklists_complete(store, job.id, job.code)
            completed_on = completion_day.isoformat()
        store.execute(
            "UPDATE calibration_jobs SET status = ?,"
            " completed_on = COALESCE(?, completed_on) WHERE id = ?",
            (target.value, completed_on, job_id),
        )
        audit_change(
            store,
            actor,
            f"job.{target.value}",
            "job",
            job_id,
            f"{job.status.value} -> {target.value}{env_note}",
        )
    return get_job(store, job_id)


def _environment_gate(store: Store, job: CalibrationJob, completion_day: date) -> str:
    """Apply the job procedure's environmental policy at completion.

    ``block`` refuses completion without an in-limits reading;
    ``warn`` allows it and returns the violations for the audit
    detail; ``off`` and procedure-less jobs are unchecked.
    """
    if job.procedure_id is None:
        return ""
    procedure = get_procedure(store, job.procedure_id)
    if procedure.env_policy == "off":
        return ""
    assessment = assess(store, procedure, on=completion_day)
    if assessment.ok:
        return ""
    detail = "; ".join(assessment.violations)
    if procedure.env_policy == "block":
        raise BlockedError(
            f"job {job.code} cannot complete: environmental conditions "
            f"for procedure {procedure.code}: {detail}"
        )
    return f" (environment warning: {detail})"


def _data_review_gate(store: Store, job: CalibrationJob, completion_day: date) -> str:
    """Second-person review binds completion once a job was submitted.

    Jobs never submitted complete under the older gates alone, so
    work already in flight is not stranded. A submitted job needs
    its latest review approved, and the checklist is recomputed on
    the completion day: readings edited after approval, or a
    standard expiring since, reopen the question instead of riding
    on a stale approval.
    """
    latest = latest_review(store, job.id)
    if latest is None:
        return ""
    if latest.status != "approved":
        raise BlockedError(
            f"job {job.code} cannot complete: data review {latest.id} is "
            f"{latest.status} (reviewer {latest.reviewer}); an approved review is required"
        )
    checklist = review_checklist(store, latest.id, on=completion_day)
    if not checklist.ready:
        raise BlockedError(
            f"job {job.code} cannot complete: approved review {latest.id} no longer "
            f"passes its checklist: {checklist.problems}"
        )
    return f" (data review {latest.id} approved by {latest.decided_by})"


def set_decision_rule(
    store: Store, *, actor: str, job_id: int, rule: DecisionRule
) -> CalibrationJob:
    """Record which decision rule a job will be certified under.

    The rule may change while the job is open; once completed (or
    cancelled) it is frozen, because changing it after the fact would
    rewrite the basis of the result.
    """
    with store.mutation(actor) as actor:
        job = get_job(store, job_id)
        if job.status in (JobStatus.COMPLETED, JobStatus.CANCELLED):
            raise InvalidTransitionError(
                f"job {job.code} is {job.status.value}; decision rule is frozen"
            )
        if job.decision_rule == rule.value:
            raise ConflictError(f"job {job.code} already uses decision rule {rule.value}")
        update_fields(store, "calibration_jobs", job_id, {"decision_rule": rule.value})
        audit_change(
            store,
            actor,
            "job.decision_rule",
            "job",
            job_id,
            f"{job.decision_rule} -> {rule.value}",
        )
    return get_job(store, job_id)


def transition_job_to(
    store: Store, actor: str, job_id: int, target: str, on: str | None = None
) -> CalibrationJob:
    """Move a job to a named status, parsing the operator's words."""
    return transition_job(
        store,
        actor=actor,
        job_id=job_id,
        target=parse_enum("status", JobStatus, target),
        on=optional_date("on", on),
    )


def set_decision_rule_by_name(store: Store, actor: str, job_id: int, rule: str) -> CalibrationJob:
    """Set a job's decision rule by name."""
    return set_decision_rule(store, actor=actor, job_id=job_id, rule=parse_decision_rule(rule))
