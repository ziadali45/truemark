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
from truemark.dates import optional_date, parse_date
from truemark.errors import ValidationError
from truemark.procedures import get_procedure
from truemark.store import Store
from truemark.validation import (
    decimal_text,
    parse_non_negative_decimal,
    parse_positive_decimal,
    require_code,
    require_positive_int,
    require_text,
)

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
    code: str,
    title: str,
    method_ref: str,
    measurand: str,
    unit: str,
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
    due = optional_date("due_on", due_on)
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
