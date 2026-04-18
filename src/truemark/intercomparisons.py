"""Measurement intercomparisons between laboratories.

An intercomparison circulates one measurand with a reference
value and its uncertainty; each participant reports a value with
their own uncertainty, and the assessment scores agreement with
the En number: the difference from the reference divided by the
root-sum-square of the two uncertainties. |En| at or under one
is satisfactory — the participant's interval and the reference
interval overlap at the stated coverage. One result per
participant, recorded while the comparison is open and not after
its closing date, so a late or second result cannot quietly
replace the evidence.
"""

from datetime import date
from decimal import Decimal
from typing import NamedTuple

from truemark import records, validation
from truemark.dates import parse_date
from truemark.errors import BlockedError, ConflictError, ValidationError
from truemark.store import Store

_COLUMNS = (
    "id, code, title, measurand, unit, reference_value, reference_uncertainty,"
    " status, opened_on, closes_on, opened_by, closed_on, note"
)
_RESULT_COLUMNS = (
    "id, intercomparison_id, participant, value, uncertainty, reported_on, reported_by, note"
)


class Intercomparison(NamedTuple):
    id: int
    code: str
    title: str
    measurand: str
    unit: str
    reference_value: Decimal
    reference_uncertainty: Decimal
    status: str
    opened_on: date
    closes_on: date
    opened_by: str
    closed_on: date | None
    note: str


class IntercomparisonResult(NamedTuple):
    id: int
    intercomparison_id: int
    participant: str
    value: Decimal
    uncertainty: Decimal
    reported_on: date
    reported_by: str
    note: str


def get_intercomparison(store: Store, intercomparison_id: int) -> Intercomparison:
    return records.get_record(
        store,
        Intercomparison,
        "intercomparisons",
        _COLUMNS,
        intercomparison_id,
        "intercomparison",
    )


def _require_open(comparison: Intercomparison) -> None:
    if comparison.status != "open":
        raise BlockedError(f"intercomparison {comparison.code} is {comparison.status}")


def _audit(store: Store, actor: str, action: str, comparison_id: int, detail: str) -> None:
    records.audit_change(
        store, actor, f"intercomparison.{action}", "intercomparison", comparison_id, detail
    )


def open_intercomparison(
    store: Store,
    *,
    actor: str,
    code: str,
    measurand: str,
    unit: str,
    title: str,
    reference_value: str,
    reference_uncertainty: str,
    opened_on: str,
    closes_on: str,
    note: str | None = None,
) -> Intercomparison:
    """Open a comparison around a reference value and its uncertainty."""
    cleaned_code = validation.require_code("code", code)
    cleaned_title = validation.require_text("title", title)
    cleaned_measurand = validation.require_text("measurand", measurand, max_length=100)
    cleaned_unit = validation.require_text("unit", unit, max_length=32)
    reference = validation.parse_non_negative_decimal("reference_value", reference_value)
    uncertainty = validation.parse_positive_decimal("reference_uncertainty", reference_uncertainty)
    opened = parse_date("opened_on", opened_on)
    closes = parse_date("closes_on", closes_on)
    if closes < opened:
        raise ValidationError(f"closes_on {closes} precedes opened_on {opened}")
    cleaned_note = validation.optional_text("note", note)
    with store.mutation(actor) as actor:
        records.ensure_unique_code(store, "intercomparisons", cleaned_code, "intercomparison")
        comparison_id = records.insert_fields(
            store,
            "intercomparisons",
            {
                "code": cleaned_code,
                "title": cleaned_title,
                "measurand": cleaned_measurand,
                "unit": cleaned_unit,
                "reference_value": validation.decimal_text(reference),
                "reference_uncertainty": validation.decimal_text(uncertainty),
                "opened_on": opened.isoformat(),
                "closes_on": closes.isoformat(),
                "opened_by": actor,
                "note": cleaned_note,
            },
        )
        _audit(store, actor, "open", comparison_id, cleaned_code)
    return get_intercomparison(store, comparison_id)


def record_result(
    store: Store,
    *,
    actor: str,
    intercomparison_id: int,
    participant: str,
    value: str,
    uncertainty: str,
    reported_on: str,
    note: str | None = None,
) -> IntercomparisonResult:
    """Record one participant result while the comparison is open."""
    comparison = get_intercomparison(store, intercomparison_id)
    _require_open(comparison)
    cleaned_participant = validation.require_text("participant", participant, max_length=100)
    measured = validation.parse_decimal("value", value)
    stated = validation.parse_positive_decimal("uncertainty", uncertainty)
    reported = parse_date("reported_on", reported_on)
    if not comparison.opened_on <= reported <= comparison.closes_on:
        raise ValidationError(
            f"reported_on {reported} outside {comparison.opened_on}..{comparison.closes_on}"
        )
    cleaned_note = validation.optional_text("note", note)
    with store.mutation(actor) as actor:
        existing = store.query_one(
            "SELECT id FROM intercomparison_results"
            " WHERE intercomparison_id = ? AND participant = ?",
            (intercomparison_id, cleaned_participant),
        )
        if existing is not None:
            raise ConflictError(f"participant already reported: {cleaned_participant}")
        result_id = records.insert_fields(
            store,
            "intercomparison_results",
            {
                "intercomparison_id": intercomparison_id,
                "participant": cleaned_participant,
                "value": validation.decimal_text(measured),
                "uncertainty": validation.decimal_text(stated),
                "reported_on": reported.isoformat(),
                "reported_by": actor,
                "note": cleaned_note,
            },
        )
        _audit(store, actor, "result", intercomparison_id, cleaned_participant)
    return records.get_record(
        store,
        IntercomparisonResult,
        "intercomparison_results",
        _RESULT_COLUMNS,
        result_id,
        "intercomparison result",
    )


def list_results(store: Store, intercomparison_id: int) -> list[IntercomparisonResult]:
    """Participant results in reporting order; comparison must exist."""
    get_intercomparison(store, intercomparison_id)
    return records.list_filtered(
        store,
        IntercomparisonResult,
        "intercomparison_results",
        _RESULT_COLUMNS,
        [("intercomparison_id", intercomparison_id)],
        "reported_on, id",
    )


def list_intercomparisons(
    store: Store, *, status: str | None = None, limit: int | None = None, offset: int = 0
) -> list[Intercomparison]:
    """Comparisons by closing date, optionally one status only."""
    records.validate_status("intercomparison", status, ("open", "closed", "cancelled"))
    return records.list_filtered(
        store,
        Intercomparison,
        "intercomparisons",
        _COLUMNS,
        [("status", status)],
        "closes_on, code",
        page=(limit, offset),
    )


def _finish(
    store: Store, actor: str, intercomparison_id: int, closed_on: str, note: str, target: str
) -> Intercomparison:
    comparison = get_intercomparison(store, intercomparison_id)
    _require_open(comparison)
    closed = parse_date("closed_on", closed_on)
    if closed < comparison.opened_on:
        raise ValidationError(f"closed_on {closed} precedes opened_on {comparison.opened_on}")
    cleaned_note = validation.require_text("note", note)
    if target == "closed" and len(list_results(store, intercomparison_id)) < 2:
        raise BlockedError("closing needs at least two participant results")
    with store.mutation(actor) as actor:
        records.update_fields(
            store,
            "intercomparisons",
            intercomparison_id,
            {"status": target, "closed_on": closed.isoformat(), "note": cleaned_note},
        )
        _audit(store, actor, target, intercomparison_id, cleaned_note)
    return get_intercomparison(store, intercomparison_id)


def close_intercomparison(
    store: Store, *, actor: str, intercomparison_id: int, closed_on: str, note: str
) -> Intercomparison:
    """Close a comparison for assessment; needs two or more results."""
    return _finish(store, actor, intercomparison_id, closed_on, note, "closed")


def cancel_intercomparison(
    store: Store, *, actor: str, intercomparison_id: int, note: str, closed_on: str
) -> Intercomparison:
    """Cancel a comparison with a reason; results stay on record."""
    return _finish(store, actor, intercomparison_id, closed_on, note, "cancelled")
