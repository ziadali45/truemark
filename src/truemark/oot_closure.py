"""Nonconformance linking and closure gates for an OOT case.

A case may carry one nonconformance — raised fresh from the case
severity or linked from the job's existing quality record — so the
quality system and the impact assessment point at each other.
Closure is the last gate: the risk decision must exist, the
customer must have been told when the decision obliges it, and no
follow-up action may still be open. Anything less would let a case
disappear from the queue while its consequences were unfinished.
"""

from truemark.dates import parse_date
from truemark.errors import ConflictError, InvalidTransitionError, ValidationError
from truemark.nonconformances import get_nonconformance, open_nonconformance
from truemark.oot_cases import NOTIFYING_DECISIONS, OotCase, get_case
from truemark.oot_workflow import require_open_case
from truemark.records import audit_change, count_where, update_fields
from truemark.specs import Severity
from truemark.store import Store
from truemark.validation import require_text

_NC_SEVERITY = {"marginal": Severity.MINOR, "major": Severity.MAJOR, "critical": Severity.CRITICAL}


def _refuse_second_link(case: OotCase) -> None:
    if case.nonconformance_id is not None:
        raise ConflictError(
            f"OOT case {case.code} already linked to nonconformance {case.nonconformance_id}"
        )


def link_nonconformance(
    store: Store, *, actor: str, case_id: int, nonconformance_id: int
) -> OotCase:
    """Attach an existing nonconformance raised on the case's job."""
    with store.mutation(actor) as actor:
        case = require_open_case(store, case_id, "link a nonconformance to")
        nc = get_nonconformance(store, nonconformance_id)
        if nc.job_id != case.job_id:
            raise ValidationError(
                f"nonconformance {nc.code} belongs to job {nc.job_id}, not the case job"
            )
        _refuse_second_link(case)
        update_fields(store, "oot_cases", case_id, {"nonconformance_id": nonconformance_id})
        audit_change(store, actor, "oot.link_nc", "oot_case", case_id, f"{case.code}:{nc.code}")
    return get_case(store, case_id)


def raise_nonconformance(store: Store, *, actor: str, case_id: int, code: str) -> OotCase:
    """Raise and link a nonconformance describing the OOT condition."""
    with store.mutation(actor) as actor:
        case = require_open_case(store, case_id, "raise a nonconformance for")
        _refuse_second_link(case)
        description = (
            f"As-found out of tolerance ({case.severity}, worst ratio "
            f"{case.worst_ratio}, {case.failed_points} point(s)); "
            f"impact case {case.code}"
        )
        nc = open_nonconformance(
            store,
            actor=actor,
            job_id=case.job_id,
            code=code,
            severity=_NC_SEVERITY[case.severity],
            description=description,
            opened_on=case.opened_on.isoformat(),
        )
        update_fields(store, "oot_cases", case_id, {"nonconformance_id": nc.id})
        audit_change(store, actor, "oot.raise_nc", "oot_case", case_id, f"{case.code}:{nc.code}")
    return get_case(store, case_id)


def close_case(store: Store, *, actor: str, case_id: int, closed_on: str, note: str) -> OotCase:
    """Close only when decided, notified if required, actions finished."""
    closed = parse_date("closed_on", closed_on)
    reasoning = require_text("note", note, max_length=1000)
    with store.mutation(actor) as actor:
        case = require_open_case(store, case_id, "close")
        if not case.decision:
            raise InvalidTransitionError(f"OOT case {case.code} has no risk decision yet")
        if case.decision in NOTIFYING_DECISIONS and case.notified_on is None:
            raise InvalidTransitionError(
                f"OOT case {case.code} decision {case.decision} requires "
                "customer notification before closure"
            )
        pending = count_where(
            store,
            "SELECT COUNT(*) FROM oot_actions WHERE case_id = ? AND status = 'open'",
            (case_id,),
        )
        if pending:
            raise InvalidTransitionError(f"OOT case {case.code} still has {pending} open action(s)")
        earliest = max(
            day for day in (case.opened_on, case.decided_on, case.notified_on) if day is not None
        )
        if closed < earliest:
            raise ValidationError(f"closed_on {closed} is before {earliest}")
        fields = dict(
            status="closed", closed_by=actor, closed_on=closed.isoformat(), closure_note=reasoning
        )
        update_fields(store, "oot_cases", case_id, fields)
        audit_change(store, actor, "oot.close", "oot_case", case_id, case.code)
    return get_case(store, case_id)
