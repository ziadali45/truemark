"""Scope listing, claim checks and status changes."""

from datetime import date
from decimal import Decimal
from typing import NamedTuple

from truemark import records
from truemark.accreditation import STATUSES, AccreditationScope, get_scope
from truemark.errors import ConflictError
from truemark.store import Store
from truemark.validation import parse_decimal, require_choice

_COLUMNS = (
    "id, code, parameter, instrument_type, range_low, range_high, unit, cmc_value, "
    "cmc_kind, coverage_factor, branch_id, valid_from, valid_to, status, "
    "accrediting_body, certificate_ref"
)


def list_scopes(
    store: Store,
    *,
    parameter: str | None = None,
    status: str | None = None,
    limit: int | None = None,
    offset: int = 0,
) -> list[AccreditationScope]:
    records.validate_status("scope", status, STATUSES)
    return records.list_filtered(
        store,
        AccreditationScope,
        "accreditation_scopes",
        _COLUMNS,
        [("parameter", parameter), ("status", status)],
        "parameter, code",
        page=(limit, offset),
    )


class ClaimCheck(NamedTuple):
    parameter: str
    value: Decimal
    unit: str
    claimed_uncertainty: Decimal
    accredited: bool
    scope_code: str
    cmc: Decimal | None
    reason: str


def check_claim(
    store: Store,
    *,
    parameter: str,
    value: str,
    unit: str,
    claimed_uncertainty: str,
    on: date,
) -> ClaimCheck:
    """Is this measurement claim inside the accredited scope and CMC?"""
    measured = parse_decimal("value", value)
    claimed = parse_decimal("claimed_uncertainty", claimed_uncertainty)
    if claimed <= 0:
        raise ConflictError("claimed_uncertainty must be positive")

    def result(accredited: bool, code: str, cmc: Decimal | None, reason: str) -> ClaimCheck:
        return ClaimCheck(parameter, measured, unit, claimed, accredited, code, cmc, reason)

    for scope in list_scopes(store, parameter=parameter, status="active"):
        if scope.unit != unit or not scope.covers(measured):
            continue
        cmc = scope.cmc_at(measured)
        if not scope.is_valid_on(on):
            return result(False, scope.code, cmc, f"scope {scope.code} is not valid on {on}")
        if claimed < cmc:
            reason = f"claimed uncertainty {claimed} is below CMC {cmc} for {scope.code}"
            return result(False, scope.code, cmc, reason)
        return result(True, scope.code, cmc, f"within scope {scope.code} at or above its CMC")
    reason = f"no active scope covers {parameter} {measured} {unit}"
    return result(False, "", None, reason)


def set_scope_status(store: Store, *, actor: str, scope_id: int, status: str) -> AccreditationScope:
    require_choice("status", status, STATUSES)
    with store.mutation(actor) as actor:
        scope = get_scope(store, scope_id)
        if scope.status == status:
            raise ConflictError(f"scope {scope.code} is already {status}")
        if scope.status == "withdrawn":
            raise ConflictError(f"scope {scope.code} is withdrawn and cannot change")
        records.update_fields(store, "accreditation_scopes", scope_id, {"status": status})
        records.audit_change(store, actor, f"scope.{status}", "scope", scope_id, scope.code)
    return get_scope(store, scope_id)
