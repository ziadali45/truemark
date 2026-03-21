"""Method uncertainty validation studies with sign-off.

A study states its acceptance criteria before collecting data:
the target expanded uncertainty, the largest tolerable bias,
the widest relative standard deviation across replicate
uncertainty estimates, and how many observations are enough.
Observations are then recorded against those frozen criteria.
The verdict is computed from the observations, never typed in,
and sign-off is separated from ownership: the study owner
submits, a different person approves or rejects, so nobody
signs off their own uncertainty claim.
"""

from datetime import date
from decimal import Decimal
from typing import NamedTuple

from truemark import records
from truemark.dates import optional_date as optional_day
from truemark.dates import parse_date
from truemark.errors import BlockedError, ConflictError, ValidationError
from truemark.procedures import get_procedure
from truemark.store import Store
from truemark.validation import (
    decimal_text,
    parse_decimal,
    parse_non_negative_decimal,
    parse_positive_decimal,
    require_code,
    require_positive_int,
    require_text,
)
from truemark.validation import optional_text as optional_note

STUDY_STATUSES = ("planned", "collecting", "in_review", "approved", "rejected")


class UncertaintyStudy(NamedTuple):
    id: int
    code: str
    title: str
    method_ref: str
    procedure_id: int | None
    measurand: str
    unit: str
    target_uncertainty: Decimal
    max_bias: Decimal
    max_rsd_pct: Decimal
    min_observations: int
    status: str
    owner: str
    planned_on: date
    due_on: date | None
    submitted_by: str
    submitted_on: date | None
    signed_by: str
    signed_on: date | None
    conclusion: str


_STUDY_COLUMNS = (
    "id, code, title, method_ref, procedure_id, measurand, unit,"
    " target_uncertainty, max_bias, max_rsd_pct, min_observations,"
    " status, owner, planned_on, due_on, submitted_by, submitted_on,"
    " signed_by, signed_on, conclusion"
)


def get_study(store: Store, study_id: int) -> UncertaintyStudy:
    args = (store, UncertaintyStudy, "uncertainty_studies", _STUDY_COLUMNS)
    return records.get_record(*args, study_id, "uncertainty study")


def create_study(
    store: Store,
    *,
    actor: str,
    title: str,
    code: str,
    measurand: str,
    unit: str,
    method_ref: str,
    target_uncertainty: str,
    max_bias: str,
    max_rsd_pct: str,
    min_observations: int,
    planned_on: str,
    procedure_id: int | None = None,
    due_on: str | None = None,
) -> UncertaintyStudy:
    """Open a study with its acceptance criteria frozen up front."""
    cleaned = require_code("code", code)
    target = parse_positive_decimal("target_uncertainty", target_uncertainty)
    bias_cap = parse_non_negative_decimal("max_bias", max_bias)
    rsd_cap = parse_positive_decimal("max_rsd_pct", max_rsd_pct)
    if rsd_cap > 100:
        raise ValidationError("max_rsd_pct must not exceed 100")
    needed = require_positive_int("min_observations", min_observations, maximum=200)
    if needed < 3:
        raise ValidationError("min_observations must be at least 3")
    planned = parse_date("planned_on", planned_on)
    due = optional_day("due_on", due_on)
    if due is not None and due < planned:
        raise ValidationError("due_on must not precede planned_on")
    with store.mutation(actor) as actor:
        if procedure_id is not None:
            get_procedure(store, procedure_id)
        study_id = records.create_coded(
            store,
            actor,
            "uncertainty_studies",
            "uncertainty study",
            "uncertainty_study",
            cleaned,
            {
                "title": require_text("title", title, max_length=200),
                "method_ref": require_text("method_ref", method_ref, max_length=120),
                "procedure_id": procedure_id,
                "measurand": require_text("measurand", measurand, max_length=80),
                "unit": require_text("unit", unit, max_length=32),
                "target_uncertainty": decimal_text(target),
                "max_bias": decimal_text(bias_cap),
                "max_rsd_pct": decimal_text(rsd_cap),
                "min_observations": needed,
                "owner": actor,
                "planned_on": planned.isoformat(),
                "due_on": due.isoformat() if due else None,
            },
        )
    return get_study(store, study_id)


def list_studies(
    store: Store, *, status: str | None = None, limit: int | None = None, offset: int = 0
) -> list[UncertaintyStudy]:
    records.validate_status("uncertainty study", status, STUDY_STATUSES)
    args = (store, UncertaintyStudy, "uncertainty_studies", _STUDY_COLUMNS)
    return records.list_filtered(*args, [("status", status)], "planned_on, code", (limit, offset))


class StudyObservation(NamedTuple):
    id: int
    study_id: int
    label: str
    observed_uncertainty: Decimal
    bias: Decimal
    recorded_by: str
    recorded_on: date
    note: str


_OBSERVATION_COLUMNS = (
    "id, study_id, label, observed_uncertainty, bias, recorded_by, recorded_on, note"
)


def add_observation(
    store: Store,
    *,
    actor: str,
    study_id: int,
    label: str,
    observed_uncertainty: str,
    bias: str,
    recorded_on: str,
    note: str | None = None,
) -> StudyObservation:
    """Record one replicate estimate; the first moves planned to collecting."""
    cleaned_label = require_text("label", label, max_length=80)
    estimate = parse_non_negative_decimal("observed_uncertainty", observed_uncertainty)
    bias_value = parse_decimal("bias", bias)
    day = parse_date("recorded_on", recorded_on)
    with store.mutation(actor) as actor:
        study = get_study(store, study_id)
        if study.status not in ("planned", "collecting"):
            raise BlockedError(f"study {study.code} is {study.status}; observations closed")
        if day < study.planned_on:
            raise ValidationError("recorded_on must not precede planned_on")
        clash = store.query_one(
            "SELECT id FROM uncertainty_observations WHERE study_id = ? AND label = ?",
            (study_id, cleaned_label),
        )
        if clash is not None:
            raise ConflictError(f"observation label already used in {study.code}: {cleaned_label}")
        observation_id = records.insert_fields(
            store,
            "uncertainty_observations",
            {
                "study_id": study_id,
                "label": cleaned_label,
                "observed_uncertainty": decimal_text(estimate),
                "bias": decimal_text(bias_value),
                "recorded_by": actor,
                "recorded_on": day.isoformat(),
                "note": optional_note("note", note),
            },
        )
        if study.status == "planned":
            fields: dict[str, object] = {"status": "collecting"}
            records.update_fields(store, "uncertainty_studies", study_id, fields)
        detail = f"{study.code}:{cleaned_label}={decimal_text(estimate)}"
        records.audit_change(
            store, actor, "uncertainty_study.observation", "uncertainty_study", study_id, detail
        )
    args = (store, StudyObservation, "uncertainty_observations", _OBSERVATION_COLUMNS)
    return records.get_record(*args, observation_id, "study observation")


def list_observations(store: Store, study_id: int) -> list[StudyObservation]:
    get_study(store, study_id)
    return records.list_records(
        store,
        StudyObservation,
        f"SELECT {_OBSERVATION_COLUMNS} FROM uncertainty_observations"
        " WHERE study_id = ? ORDER BY recorded_on, id",
        (study_id,),
    )


class StudyAssessment(NamedTuple):
    study_id: int
    code: str
    status: str
    observations: int
    mean_uncertainty: Decimal | None
    max_observed_uncertainty: Decimal | None
    rsd_pct: Decimal | None
    worst_bias: Decimal | None
    enough_observations: bool
    within_target: bool
    bias_within_cap: bool
    rsd_within_cap: bool
    verdict: str


def assess_study(store: Store, study_id: int) -> StudyAssessment:
    """Computed verdict against the frozen acceptance criteria.

    Every observation must sit at or under the target, not just
    the mean: a method that occasionally blows its uncertainty
    budget has not validated, however good its average looks.
    """
    study = get_study(store, study_id)
    rows = list_observations(store, study_id)
    estimates = [row.observed_uncertainty for row in rows]
    mean = sum(estimates, Decimal(0)) / len(estimates) if estimates else None
    rsd: Decimal | None = None
    if mean is not None and len(estimates) >= 2 and mean > 0:
        squared = sum(((value - mean) ** 2 for value in estimates), Decimal(0))
        variance = squared / (len(estimates) - 1)
        rsd = variance.sqrt() / mean * 100
    worst_bias = max((abs(row.bias) for row in rows), default=None)
    enough = len(rows) >= study.min_observations
    within = bool(estimates) and max(estimates) <= study.target_uncertainty
    bias_ok = worst_bias is not None and worst_bias <= study.max_bias
    rsd_ok = rsd is not None and rsd <= study.max_rsd_pct
    if not enough:
        verdict = "incomplete"
    elif within and bias_ok and rsd_ok:
        verdict = "pass"
    else:
        verdict = "fail"
    return StudyAssessment(
        study_id=study_id,
        code=study.code,
        status=study.status,
        observations=len(rows),
        mean_uncertainty=mean,
        max_observed_uncertainty=max(estimates) if estimates else None,
        rsd_pct=rsd,
        worst_bias=worst_bias,
        enough_observations=enough,
        within_target=within,
        bias_within_cap=bias_ok,
        rsd_within_cap=rsd_ok,
        verdict=verdict,
    )


def submit_study(store: Store, *, actor: str, study_id: int, submitted_on: str) -> UncertaintyStudy:
    """Hand a collecting study to review once enough data exists."""
    day = parse_date("submitted_on", submitted_on)
    with store.mutation(actor) as actor:
        study = get_study(store, study_id)
        if study.status != "collecting":
            raise BlockedError(f"study {study.code} is {study.status}; cannot submit")
        if day < study.planned_on:
            raise ValidationError("submitted_on must not precede planned_on")
        assessment = assess_study(store, study_id)
        if not assessment.enough_observations:
            raise BlockedError(
                f"study {study.code} has {assessment.observations} of"
                f" {study.min_observations} required observations"
            )
        fields: dict[str, object] = {
            "status": "in_review",
            "submitted_by": actor,
            "submitted_on": day.isoformat(),
        }
        records.update_fields(store, "uncertainty_studies", study_id, fields)
        detail = f"{study.code}:{assessment.verdict}"
        records.audit_change(
            store, actor, "uncertainty_study.submit", "uncertainty_study", study_id, detail
        )
    return get_study(store, study_id)


def sign_off_study(
    store: Store, *, actor: str, study_id: int, outcome: str, signed_on: str, conclusion: str
) -> UncertaintyStudy:
    """Approve or reject an in-review study, never by its owner.

    Approval additionally requires a passing computed verdict, so
    sign-off cannot wave through a method whose observations
    broke the criteria stated before collection began.
    """
    if outcome not in ("approved", "rejected"):
        raise ValidationError("outcome must be approved or rejected")
    day = parse_date("signed_on", signed_on)
    text = require_text("conclusion", conclusion, max_length=1000)
    with store.mutation(actor) as actor:
        study = get_study(store, study_id)
        if study.status != "in_review":
            raise BlockedError(f"study {study.code} is {study.status}; not in review")
        if actor == study.owner:
            raise BlockedError(f"study owner {actor} cannot sign off their own study")
        if study.submitted_on is not None and day < study.submitted_on:
            raise ValidationError("signed_on must not precede submitted_on")
        verdict = assess_study(store, study_id).verdict
        if outcome == "approved" and verdict != "pass":
            raise BlockedError(f"cannot approve study {study.code}: verdict is {verdict}")
        fields: dict[str, object] = {
            "status": outcome,
            "signed_by": actor,
            "signed_on": day.isoformat(),
            "conclusion": text,
        }
        records.update_fields(store, "uncertainty_studies", study_id, fields)
        detail = f"{study.code}:{verdict}"
        records.audit_change(
            store, actor, f"uncertainty_study.{outcome}", "uncertainty_study", study_id, detail
        )
    return get_study(store, study_id)


class StudySummary(NamedTuple):
    status: str
    studies: int
    overdue: int
    oldest_due_on: date | None


def study_summary(store: Store, *, as_of: str) -> list[StudySummary]:
    """Register load per status, with overdue open studies visible."""
    day = parse_date("as_of", as_of)
    rows = list_studies(store)
    summary: list[StudySummary] = []
    for status in STUDY_STATUSES:
        members = [row for row in rows if row.status == status]
        open_due = [
            row.due_on
            for row in members
            if row.due_on is not None and status in ("planned", "collecting", "in_review")
        ]
        summary.append(
            StudySummary(
                status=status,
                studies=len(members),
                overdue=sum(1 for due in open_due if due < day),
                oldest_due_on=min(open_due) if open_due else None,
            )
        )
    return summary
