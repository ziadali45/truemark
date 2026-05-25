"""Accreditation readiness: expiry horizon and coverage gaps.

The scope register says what the laboratory may claim today.
Readiness asks the forward questions an assessor will ask:
which claims expire before the next assessment visit, and
where does the accredited range have holes a customer could
fall into? Both read the same scope rows the claim check
uses, judged on an explicit as-of day, so the answer the
quality manager rehearses with is the answer the register
would give on that day.
"""

from datetime import date
from decimal import Decimal
from typing import NamedTuple

from truemark.accreditation import AccreditationScope, get_scope
from truemark.accreditation_checks import list_scopes
from truemark.dates import parse_date
from truemark.errors import ValidationError
from truemark.store import Store
from truemark.validation import parse_decimal, require_text


class ExpiryRow(NamedTuple):
    scope_code: str
    parameter: str
    unit: str
    valid_to: date | None
    days_left: int | None
    bucket: str


def _bucket(days_left: int | None) -> str:
    if days_left is None:
        return "open-ended"
    if days_left < 0:
        return "expired"
    if days_left <= 90:
        return "within-90-days"
    if days_left <= 180:
        return "within-180-days"
    if days_left <= 365:
        return "within-a-year"
    return "beyond-a-year"


def expiry_horizon(store: Store, *, as_of: str, within_days: int | None = None) -> list[ExpiryRow]:
    """Active scopes by time left, soonest expiry first.

    Open-ended scopes sort last: they carry no expiry risk,
    but they stay on the list because an assessor asks why a
    claim has no end date. ``within_days`` narrows to the
    renewal window being planned; expired scopes always show,
    since an expired-but-active claim is the urgent row.
    """
    if within_days is not None and (isinstance(within_days, bool) or not 0 <= within_days <= 3650):
        raise ValidationError("within_days must be between 0 and 3650")
    day = parse_date("as_of", as_of)
    rows: list[ExpiryRow] = []
    for scope in list_scopes(store, status="active"):
        days_left = None if scope.valid_to is None else (scope.valid_to - day).days
        if within_days is not None and days_left is not None and days_left > within_days:
            continue
        if within_days is not None and days_left is None:
            continue
        rows.append(
            ExpiryRow(
                scope_code=scope.code,
                parameter=scope.parameter,
                unit=scope.unit,
                valid_to=scope.valid_to,
                days_left=days_left,
                bucket=_bucket(days_left),
            )
        )
    return sorted(rows, key=lambda row: (row.days_left is None, row.days_left or 0, row.scope_code))


class CoverageGap(NamedTuple):
    parameter: str
    unit: str
    gap_low: Decimal
    gap_high: Decimal
    width: Decimal


def coverage_gaps(
    store: Store, *, parameter: str, unit: str, range_low: str, range_high: str, as_of: str
) -> list[CoverageGap]:
    """Holes in accredited coverage over one requested interval.

    Active scopes valid on the as-of day are clipped to the
    interval and merged; whatever remains uncovered is a gap
    the laboratory must not claim across, however good the
    neighbouring CMC looks. Touching ranges leave no gap.
    """
    wanted_parameter = require_text("parameter", parameter, max_length=100)
    wanted_unit = require_text("unit", unit, max_length=32)
    low = parse_decimal("range_low", range_low)
    high = parse_decimal("range_high", range_high)
    if high <= low:
        raise ValidationError(f"range_high {high} must exceed range_low {low}")
    day = parse_date("as_of", as_of)
    clipped: list[tuple[Decimal, Decimal]] = []
    for scope in list_scopes(store, parameter=wanted_parameter, status="active"):
        if scope.unit != wanted_unit or not scope.is_valid_on(day):
            continue
        start = max(scope.range_low, low)
        end = min(scope.range_high, high)
        if start < end:
            clipped.append((start, end))
    gaps: list[CoverageGap] = []
    cursor = low
    for start, end in sorted(clipped):
        if start > cursor:
            gaps.append(CoverageGap(wanted_parameter, wanted_unit, cursor, start, start - cursor))
        cursor = max(cursor, end)
    if cursor < high:
        gaps.append(CoverageGap(wanted_parameter, wanted_unit, cursor, high, high - cursor))
    return gaps


class ParameterCoverage(NamedTuple):
    parameter: str
    unit: str
    active_scopes: int
    suspended_scopes: int
    withdrawn_scopes: int
    covered_low: Decimal | None
    covered_high: Decimal | None
    nearest_expiry: date | None


def parameter_coverage(store: Store, *, as_of: str) -> list[ParameterCoverage]:
    """One row per parameter/unit: how much claim is standing.

    Suspended and withdrawn scopes count beside the active
    ones because a parameter whose only scope was suspended
    last month is a different conversation from one that was
    never accredited. The covered span reads active scopes
    valid on the day only.
    """
    day = parse_date("as_of", as_of)
    groups: dict[tuple[str, str], list[AccreditationScope]] = {}
    for scope in list_scopes(store):
        groups.setdefault((scope.parameter, scope.unit), []).append(scope)
    rows: list[ParameterCoverage] = []
    for (parameter, unit), scopes in sorted(groups.items()):
        standing = [s for s in scopes if s.status == "active" and s.is_valid_on(day)]
        expiries = [s.valid_to for s in standing if s.valid_to is not None]
        rows.append(
            ParameterCoverage(
                parameter=parameter,
                unit=unit,
                active_scopes=sum(1 for s in scopes if s.status == "active"),
                suspended_scopes=sum(1 for s in scopes if s.status == "suspended"),
                withdrawn_scopes=sum(1 for s in scopes if s.status == "withdrawn"),
                covered_low=min((s.range_low for s in standing), default=None),
                covered_high=max((s.range_high for s in standing), default=None),
                nearest_expiry=min(expiries, default=None),
            )
        )
    return rows


class CmcPoint(NamedTuple):
    scope_code: str
    at_value: Decimal
    cmc: Decimal
    cmc_kind: str
    coverage_factor: Decimal


def cmc_profile(store: Store, scope_id: int) -> list[CmcPoint]:
    """The CMC a scope promises at its low, middle and high ends.

    A relative-ppm scope promises almost nothing near zero and
    a great deal at the top of its range; reading the three
    points side by side is how a reviewer spots a CMC table
    copied from a neighbouring range.
    """
    scope = get_scope(store, scope_id)
    middle = (scope.range_low + scope.range_high) / 2
    points = []
    for value in (scope.range_low, middle, scope.range_high):
        points.append(
            CmcPoint(
                scope_code=scope.code,
                at_value=value,
                cmc=scope.cmc_at(value),
                cmc_kind=scope.cmc_kind,
                coverage_factor=scope.coverage_factor,
            )
        )
    return points
