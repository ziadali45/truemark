"""Accreditation scope management with CMC tables.

Per parameter and range, the CMC the laboratory may claim — absolute
or relative ppm. Overlapping active entries are refused.
"""

from datetime import date
from decimal import Decimal
from typing import NamedTuple

from truemark import records
from truemark.dates import optional_date, parse_date
from truemark.errors import ConflictError, ValidationError
from truemark.store import Store
from truemark.validation import (
    decimal_text,
    optional_text,
    parse_decimal,
    parse_positive_decimal,
    require_choice,
    require_code,
    require_text,
)

STATUSES = ("active", "suspended", "withdrawn")
CMC_KINDS = ("absolute", "relative_ppm")


class AccreditationScope(NamedTuple):
    id: int
    code: str
    parameter: str
    instrument_type: str
    range_low: Decimal
    range_high: Decimal
    unit: str
    cmc_value: Decimal
    cmc_kind: str
    coverage_factor: Decimal
    branch_id: int | None
    valid_from: date
    valid_to: date | None
    status: str
    accrediting_body: str
    certificate_ref: str

    def covers(self, value: Decimal) -> bool:
        return self.range_low <= value <= self.range_high

    def cmc_at(self, value: Decimal) -> Decimal:
        """CMC as an absolute uncertainty at a measured value."""
        if self.cmc_kind == "relative_ppm":
            return abs(value) * self.cmc_value / Decimal(1000000)
        return self.cmc_value

    def is_valid_on(self, day: date) -> bool:
        return (
            self.status == "active"
            and self.valid_from <= day
            and (self.valid_to is None or day <= self.valid_to)
        )


SCOPE_COLUMNS = (
    "id, code, parameter, instrument_type, range_low, range_high, unit, cmc_value, "
    "cmc_kind, coverage_factor, branch_id, valid_from, valid_to, status, "
    "accrediting_body, certificate_ref"
)


def create_scope(
    store: Store,
    *,
    actor: str,
    code: str,
    parameter: str,
    range_low: str,
    range_high: str,
    unit: str,
    cmc_value: str,
    valid_from: str,
    instrument_type: str | None = None,
    cmc_kind: str = "absolute",
    coverage_factor: str = "2",
    branch_id: int | None = None,
    valid_to: str | None = None,
    accrediting_body: str | None = None,
    certificate_ref: str | None = None,
) -> AccreditationScope:
    cleaned = require_code("code", code)
    low = parse_decimal("range_low", range_low)
    high = parse_decimal("range_high", range_high)
    if high <= low:
        raise ValidationError(f"range_high {high} must exceed range_low {low}")
    require_choice("cmc_kind", cmc_kind, CMC_KINDS)
    start = parse_date("valid_from", valid_from)
    end = optional_date("valid_to", valid_to)
    if end is not None and end < start:
        raise ValidationError(f"valid_to {end} is before valid_from {start}")
    cleaned_parameter = require_text("parameter", parameter, max_length=100)
    cleaned_unit = require_text("unit", unit, max_length=32)
    with store.mutation(actor) as actor:
        active = records.list_filtered(
            store,
            AccreditationScope,
            "accreditation_scopes",
            SCOPE_COLUMNS,
            [("parameter", cleaned_parameter), ("status", "active")],
            "code",
        )
        for existing in active:
            overlaps = existing.range_low < high and low < existing.range_high
            if existing.unit == cleaned_unit and overlaps:
                raise ConflictError(
                    f"scope {existing.code} already covers {cleaned_parameter} "
                    f"{existing.range_low}..{existing.range_high} {cleaned_unit}"
                )
        records.ensure_unique_code(store, "accreditation_scopes", cleaned, "scope")
        scope_id = records.insert_fields(
            store,
            "accreditation_scopes",
            {
                "code": cleaned,
                "parameter": cleaned_parameter,
                "instrument_type": optional_text("instrument_type", instrument_type),
                "range_low": decimal_text(low),
                "range_high": decimal_text(high),
                "unit": cleaned_unit,
                "cmc_value": decimal_text(parse_positive_decimal("cmc_value", cmc_value)),
                "cmc_kind": cmc_kind,
                "coverage_factor": decimal_text(
                    parse_positive_decimal("coverage_factor", coverage_factor)
                ),
                "branch_id": branch_id,
                "valid_from": start.isoformat(),
                "valid_to": end.isoformat() if end else None,
                "accrediting_body": optional_text("accrediting_body", accrediting_body),
                "certificate_ref": optional_text("certificate_ref", certificate_ref),
            },
        )
        records.audit_created(
            store, actor=actor, entity_type="scope", entity_id=scope_id, code=cleaned
        )
    return get_scope(store, scope_id)


def get_scope(store: Store, scope_id: int) -> AccreditationScope:
    return records.get_record(
        store, AccreditationScope, "accreditation_scopes", SCOPE_COLUMNS, scope_id, "scope"
    )
