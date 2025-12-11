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
