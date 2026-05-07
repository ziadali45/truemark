"""Reference standards: traceability chain, calibration expiry, uncertainty.

A standard may only support calibration work while it is active and inside
its calibration interval; expiry checks live here so jobs and certificates
share one definition.
"""

from datetime import date

from truemark.dates import parse_date
from truemark.errors import BlockedError, ExpiredStandardError, ValidationError
from truemark.records import (
    audit_change,
    create_coded,
    flip_active,
    get_by_code,
    get_record,
    list_page,
)
from truemark.specs import ReferenceStandard
from truemark.store import Store
from truemark.validation import (
    decimal_text,
    parse_non_negative_decimal,
    require_code,
    require_text,
)

_COLUMNS = (
    "id, code, name, serial, traceability_ref, calibrated_on, expires_on, uncertainty, unit, "
    "active, parent_standard_id"
)


def create_standard(
    store: Store,
    *,
    actor: str,
    code: str,
    name: str,
    serial: str,
    traceability_ref: str,
    calibrated_on: str,
    expires_on: str,
    uncertainty: str,
    unit: str,
) -> ReferenceStandard:
    code = require_code("code", code)
    name = require_text("name", name)
    serial = require_text("serial", serial)
    traceability_ref = require_text("traceability_ref", traceability_ref)
    calibrated = parse_date("calibrated_on", calibrated_on)
    expires = parse_date("expires_on", expires_on)
    if expires <= calibrated:
        raise ValidationError(f"expires_on ({expires}) must be after calibrated_on ({calibrated})")
    uncertainty_value = parse_non_negative_decimal("uncertainty", uncertainty)
    unit = require_text("unit", unit, max_length=32)
    with store.mutation(actor) as actor:
        standard_id = create_coded(
            store,
            actor,
            "reference_standards",
            "reference standard",
            "standard",
            code,
            {
                "name": name,
                "serial": serial,
                "traceability_ref": traceability_ref,
                "calibrated_on": calibrated.isoformat(),
                "expires_on": expires.isoformat(),
                "uncertainty": decimal_text(uncertainty_value),
                "unit": unit,
            },
        )
    return get_standard(store, standard_id)


def get_standard(store: Store, standard_id: int) -> ReferenceStandard:
    return get_record(
        store,
        ReferenceStandard,
        "reference_standards",
        _COLUMNS,
        standard_id,
        "reference standard",
    )


def get_standard_by_code(store: Store, code: str) -> ReferenceStandard:
    return get_by_code(
        store, ReferenceStandard, "reference_standards", _COLUMNS, code, "reference standard"
    )


def list_standards(
    store: Store,
    *,
    expiring_before: date | None = None,
    limit: int | None = None,
    offset: int = 0,
) -> list[ReferenceStandard]:
    expiry = expiring_before.isoformat() if expiring_before else None
    standards_sql = f"SELECT {_COLUMNS} FROM reference_standards"
    standards_sql += " WHERE (? IS NULL OR expires_on <= ?) ORDER BY expires_on, code"
    standards_page = (limit, offset)
    return list_page(store, ReferenceStandard, standards_sql, (expiry, expiry), page=standards_page)


def require_usable_standard(store: Store, standard_id: int, *, on: date) -> ReferenceStandard:
    """Fetch a standard and refuse unusable ones for work on ``on``.

    Retired, expired, not-yet-calibrated and quarantined standards
    are all refused here, so job creation, assignment, completion
    and certificate issue share the one definition of usable.
    """
    standard = get_standard(store, standard_id)
    if not standard.active:
        raise ExpiredStandardError(f"reference standard {standard.code} is retired")
    quarantined = store.query_one(
        "SELECT id FROM check_quarantines WHERE standard_id = ? AND status = 'open'",
        (standard_id,),
    )
    if quarantined is not None:
        raise BlockedError(
            f"reference standard {standard.code} is quarantined after a failed "
            "intermediate check; a second-person passing recheck must release it"
        )
    if standard.is_expired_on(on):
        raise ExpiredStandardError(
            f"reference standard {standard.code} expired on {standard.expires_on}, "
            f"cannot support work on {on}"
        )
    if on < standard.calibrated_on:
        raise ExpiredStandardError(
            f"reference standard {standard.code} was not calibrated until "
            f"{standard.calibrated_on}, cannot support work on {on}"
        )
    return standard


def retire_standard(store: Store, *, actor: str, standard_id: int) -> ReferenceStandard:
    with store.mutation(actor) as actor:
        standard = get_standard(store, standard_id)
        flip_active(
            store,
            actor=actor,
            table="reference_standards",
            entity_type="standard",
            entity_id=standard_id,
            code=standard.code,
            current=standard.active,
            active=False,
            action="standard.retire",
            inactive_word="retired",
            label="reference standard",
        )
    return get_standard(store, standard_id)


def set_parent_standard(
    store: Store, *, actor: str, standard_id: int, parent_id: int | None
) -> ReferenceStandard:
    """Link a standard to the standard it was calibrated against.

    A standard with no parent is a chain root: its traceability rests
    on the external reference recorded at creation. Linking refuses
    self-reference, cycles, unit mismatches, and a parent that was not
    in calibration on the day this standard was calibrated — a chain
    is only as honest as its weakest link.
    """
    with store.mutation(actor) as actor:
        standard = get_standard(store, standard_id)
        if parent_id is not None:
            if parent_id == standard_id:
                raise ValidationError(f"standard {standard.code} cannot be its own parent")
            parent = get_standard(store, parent_id)
            if parent.unit != standard.unit:
                raise BlockedError(
                    f"parent {parent.code} unit {parent.unit!r} does not match "
                    f"{standard.code} unit {standard.unit!r}"
                )
            if not parent.calibrated_on <= standard.calibrated_on <= parent.expires_on:
                raise BlockedError(
                    f"parent {parent.code} was not in calibration on "
                    f"{standard.calibrated_on} when {standard.code} was calibrated "
                    f"(parent interval {parent.calibrated_on} to {parent.expires_on})"
                )
            ancestor: ReferenceStandard | None = parent
            seen: set[int] = set()
            while ancestor is not None:
                if ancestor.id == standard_id or ancestor.id in seen:
                    raise BlockedError(
                        f"linking {standard.code} under {parent.code} would create a cycle"
                    )
                seen.add(ancestor.id)
                ancestor = (
                    get_standard(store, ancestor.parent_standard_id)
                    if ancestor.parent_standard_id is not None
                    else None
                )
        store.execute(
            "UPDATE reference_standards SET parent_standard_id = ? WHERE id = ?",
            (parent_id, standard_id),
        )
        audit_change(
            store,
            actor,
            "standard.parent",
            "standard",
            standard_id,
            f"{standard.code} parent={parent_id}",
        )
    return get_standard(store, standard_id)
