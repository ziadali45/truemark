"""Technician training records and training-hour summaries."""

from datetime import date
from typing import NamedTuple

from truemark.dates import parse_date
from truemark.errors import BlockedError, ValidationError
from truemark.records import audit_change, insert_fields, list_page
from truemark.store import Store
from truemark.technicians import get_technician
from truemark.validation import require_text

OUTCOMES = ("pass", "fail", "attended")


class TrainingRecord(NamedTuple):
    id: int
    technician_id: int
    course: str
    provider: str
    completed_on: date
    hours: float
    outcome: str
    certificate_ref: str


class TrainingSummary(NamedTuple):
    technician_code: str
    courses: int
    passed: int
    failed: int
    total_hours: float
    latest_on: str | None


_COLUMNS = "id, technician_id, course, provider, completed_on, hours, outcome, certificate_ref"


def record_training(
    store: Store,
    *,
    actor: str,
    technician_id: int,
    course: str,
    completed_on: str,
    hours: float = 0.0,
    outcome: str = "attended",
    provider: str = "",
    certificate_ref: str = "",
) -> TrainingRecord:
    technician = get_technician(store, technician_id)
    if not technician.active:
        raise BlockedError(f"technician {technician.code} is inactive")
    if outcome not in OUTCOMES:
        raise ValidationError(f"outcome must be one of: {', '.join(OUTCOMES)}")
    if hours < 0 or hours > 1000:
        raise ValidationError("hours must be between 0 and 1000")
    completed = parse_date("completed_on", completed_on)
    with store.mutation(actor) as actor:
        record_id = insert_fields(
            store,
            "training_records",
            {
                "technician_id": technician_id,
                "course": require_text("course", course, max_length=160),
                "provider": provider.strip(),
                "completed_on": completed.isoformat(),
                "hours": hours,
                "outcome": outcome,
                "certificate_ref": certificate_ref.strip(),
            },
        )
        detail = f"{technician.code}:{course.strip()}:{outcome}"
        audit_change(store, actor, "training.record", "technician", technician_id, detail)
    rows = list_page(
        store,
        TrainingRecord,
        f"SELECT {_COLUMNS} FROM training_records WHERE id = ?",
        (record_id,),
    )
    return rows[0]


def list_training(
    store: Store, *, technician_id: int | None = None, limit: int = 100, offset: int = 0
) -> list[TrainingRecord]:
    if technician_id is not None:
        get_technician(store, technician_id)
    clause = " WHERE technician_id = ?" if technician_id is not None else ""
    params = (technician_id,) if technician_id is not None else ()
    return list_page(
        store,
        TrainingRecord,
        f"SELECT {_COLUMNS} FROM training_records{clause} ORDER BY completed_on DESC, id DESC",
        params,
        page=(limit, offset),
    )


def training_summary(store: Store, *, since: str | None = None) -> list[TrainingSummary]:
    """Per-technician course counts and hours, optionally since a date."""
    clause = ""
    params: tuple[object, ...] = ()
    if since is not None:
        clause = " AND tr.completed_on >= ?"
        params = (parse_date("since", since).isoformat(),)
    rows = store.query_all(
        "SELECT t.code AS code, COUNT(tr.id) AS courses,"
        " SUM(CASE WHEN tr.outcome = 'pass' THEN 1 ELSE 0 END) AS passed,"
        " SUM(CASE WHEN tr.outcome = 'fail' THEN 1 ELSE 0 END) AS failed,"
        " COALESCE(SUM(tr.hours), 0) AS hours, MAX(tr.completed_on) AS latest"
        " FROM technicians t LEFT JOIN training_records tr"
        f" ON tr.technician_id = t.id{clause} GROUP BY t.code ORDER BY t.code",
        params,
    )
    return [
        TrainingSummary(
            str(r["code"]),
            int(r["courses"]),
            int(r["passed"] or 0),
            int(r["failed"] or 0),
            float(r["hours"]),
            str(r["latest"]) if r["latest"] else None,
        )
        for r in rows
    ]
