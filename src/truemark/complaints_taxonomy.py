"""Root-cause taxonomy for customer complaints.

The free-text root cause on a complaint explains one case; the
taxonomy makes cases comparable. Every classified complaint
carries one category and one subcategory from the closed lists
below, so management review can trend causes by period instead
of reading prose. Classification is refused before investigation
starts (a cause named at receipt is a guess) and for rejected
complaints (assessed not substantiated, so no cause to trend).
Reclassification replaces the row and audits the change, because
investigation sometimes overturns the first cause named.
"""

from datetime import date
from typing import NamedTuple

from truemark import records
from truemark.complaints import get_complaint
from truemark.dates import parse_date
from truemark.errors import BlockedError, NotFoundError, ValidationError
from truemark.store import Store
from truemark.validation import optional_text, require_choice

TAXONOMY: dict[str, tuple[str, ...]] = {
    "equipment": ("instrument_drift", "overdue_calibration", "standard_expired", "damage"),
    "method": ("procedure_gap", "wrong_method", "calculation_error", "uncertainty_understated"),
    "personnel": ("training_gap", "transcription", "missed_step", "supervision"),
    "environment": ("temperature_excursion", "humidity", "power", "contamination"),
    "materials": ("consumable_quality", "sample_handling", "packaging"),
    "management": ("scheduling", "capacity", "communication", "pricing"),
    "customer_input": ("wrong_specification", "late_information", "damaged_on_arrival"),
    "documentation": ("certificate_error", "report_delay", "record_missing"),
}
CATEGORIES = tuple(TAXONOMY)
_CLASSIFIABLE = ("investigating", "responded", "closed")
_COLUMNS = "complaint_id, root_cause_category, subcategory, rationale, classified_on, classified_by"


class Classification(NamedTuple):
    complaint_id: int
    root_cause_category: str
    subcategory: str
    rationale: str
    classified_on: date
    classified_by: str


class TaxonomyRow(NamedTuple):
    root_cause_category: str
    subcategory: str


def taxonomy_rows() -> list[TaxonomyRow]:
    """Every category/subcategory pair an operator may choose."""
    return [
        TaxonomyRow(category, subcategory)
        for category, subcategories in TAXONOMY.items()
        for subcategory in subcategories
    ]


def taxonomy_catalog(store: Store) -> list[TaxonomyRow]:
    """The taxonomy as a register listing, for operator surfaces."""
    return taxonomy_rows()


def get_classification(store: Store, complaint_id: int) -> Classification:
    get_complaint(store, complaint_id)
    row = records.get_optional(
        store, Classification, "complaint_classifications", _COLUMNS, "complaint_id", complaint_id
    )
    if row is None:
        raise NotFoundError(f"complaint {complaint_id} is not classified")
    return row


def classify_complaint(
    store: Store,
    *,
    actor: str,
    complaint_id: int,
    root_cause_category: str,
    subcategory: str,
    classified_on: str,
    rationale: str | None = None,
) -> Classification:
    """Classify (or reclassify) one complaint's root cause."""
    require_choice("root_cause_category", root_cause_category, CATEGORIES)
    require_choice("subcategory", subcategory, TAXONOMY[root_cause_category])
    day = parse_date("classified_on", classified_on)
    complaint = get_complaint(store, complaint_id)
    if complaint.status not in _CLASSIFIABLE:
        raise BlockedError(
            f"complaint {complaint.code} is {complaint.status}; "
            "classification needs investigation under way"
        )
    if day < complaint.received_on:
        raise ValidationError("classified_on must not precede the complaint receipt")
    fields = {
        "complaint_id": complaint_id,
        "root_cause_category": root_cause_category,
        "subcategory": subcategory,
        "rationale": optional_text("rationale", rationale, max_length=500),
        "classified_on": day.isoformat(),
    }
    with store.mutation(actor) as actor:
        existing = store.query_one(
            "SELECT complaint_id FROM complaint_classifications WHERE complaint_id = ?",
            (complaint_id,),
        )
        if existing is None:
            records.insert_fields(
                store, "complaint_classifications", {**fields, "classified_by": actor}
            )
        else:
            store.execute(
                "UPDATE complaint_classifications SET root_cause_category = ?,"
                " subcategory = ?, rationale = ?, classified_on = ?,"
                " classified_by = ? WHERE complaint_id = ?",
                (
                    root_cause_category,
                    subcategory,
                    fields["rationale"],
                    day.isoformat(),
                    actor,
                    complaint_id,
                ),
            )
        records.audit_change(
            store,
            actor,
            "complaint.classify",
            "complaint",
            complaint_id,
            f"{complaint.code}:{root_cause_category}/{subcategory}",
        )
    return get_classification(store, complaint_id)


class TrendRow(NamedTuple):
    period: str
    root_cause_category: str
    subcategory: str
    complaints: int
    share_pct: float


class UnclassifiedRow(NamedTuple):
    complaint_id: int
    complaint_code: str
    status: str
    severity: str
    received_on: date


def classification_trend(store: Store, *, since: date, until: date) -> list[TrendRow]:
    """Classified complaints by receipt month, category and subcategory.

    The period is the receipt month, not the classification month,
    so a backlog classified late does not move causes between
    periods. Share is of all classified complaints in the window.
    """
    if until < since:
        raise ValidationError("until must not precede since")
    rows = store.query_all(
        "SELECT substr(c.received_on, 1, 7) AS period,"
        " x.root_cause_category, x.subcategory, COUNT(*) AS n"
        " FROM complaints c JOIN complaint_classifications x"
        " ON x.complaint_id = c.id"
        " WHERE c.received_on BETWEEN ? AND ?"
        " GROUP BY period, x.root_cause_category, x.subcategory"
        " ORDER BY period, n DESC, x.root_cause_category, x.subcategory",
        (since.isoformat(), until.isoformat()),
    )
    total = sum(int(row["n"]) for row in rows)
    return [
        TrendRow(
            period=str(row["period"]),
            root_cause_category=str(row["root_cause_category"]),
            subcategory=str(row["subcategory"]),
            complaints=int(row["n"]),
            share_pct=round(100.0 * int(row["n"]) / total, 1) if total else 0.0,
        )
        for row in rows
    ]


def unclassified_complaints(store: Store) -> list[UnclassifiedRow]:
    """Investigating-or-later complaints still missing a classification."""
    return records.list_records(
        store,
        UnclassifiedRow,
        "SELECT c.id AS complaint_id, c.code AS complaint_code, c.status,"
        " c.severity, c.received_on FROM complaints c"
        " LEFT JOIN complaint_classifications x ON x.complaint_id = c.id"
        " WHERE x.complaint_id IS NULL"
        " AND c.status IN ('investigating', 'responded', 'closed')"
        " ORDER BY c.received_on, c.code",
    )


def taxonomy_summary(store: Store, *, since: date, until: date) -> dict[str, object]:
    """Category totals plus classification coverage for a period."""
    trend = classification_trend(store, since=since, until=until)
    by_category: dict[str, int] = {}
    for row in trend:
        by_category[row.root_cause_category] = (
            by_category.get(row.root_cause_category, 0) + row.complaints
        )
    classified = sum(by_category.values())
    eligible = records.count_where(
        store,
        "SELECT COUNT(*) FROM complaints WHERE received_on BETWEEN ? AND ?"
        " AND status IN ('investigating', 'responded', 'closed')",
        (since.isoformat(), until.isoformat()),
    )
    top = max(by_category, key=lambda name: by_category[name]) if by_category else None
    return {
        "since": since,
        "until": until,
        "classified": classified,
        "eligible": eligible,
        "coverage_pct": round(100.0 * classified / eligible, 1) if eligible else None,
        "by_category": by_category,
        "top_category": top,
    }
