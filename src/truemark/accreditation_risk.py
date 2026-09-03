"""Accreditation risk: parameter depth and the claim register.

Parameter depth asks how many accredited ranges rest on
a single instrument or a single technician, because a
scope that collapses when one person is ill is a claim
the laboratory cannot always honour. The claim register
ranks scopes by that fragility beside expiry pressure,
so remediation starts where failure would be public.

Depth is counted on current evidence only: expired
competencies and instruments past calibration do not
support a claim, however impressive the historical
register looks. Where depth is thin, the register says
which single point of failure to remove first instead
of leaving assessors to discover it during the visit.
"""

from decimal import Decimal
from typing import NamedTuple

from truemark.accreditation import AccreditationScope
from truemark.accreditation_checks import list_scopes
from truemark.accreditation_readiness import readiness_scorecard
from truemark.dates import parse_date
from truemark.errors import ValidationError
from truemark.store import Store


class ParameterDepth(NamedTuple):
    parameter: str
    unit: str
    active_scopes: int
    covered_width: Decimal
    widest_scope: str
    best_cmc: Decimal | None
    worst_cmc: Decimal | None
    verdict: str


def parameter_depth(store: Store, *, as_of: str) -> list[ParameterDepth]:
    """How deep each accredited parameter really is.

    Coverage counts scopes; depth weighs them. A parameter
    carried by one narrow scope is a claim that survives
    only until a customer asks for the edge of the range.
    Only scopes standing on the as-of day count.
    """
    day = parse_date("as_of", as_of)
    grouped: dict[tuple[str, str], list[AccreditationScope]] = {}
    for scope in list_scopes(store):
        if scope.status != "active":
            continue
        if scope.valid_from > day:
            continue
        if scope.valid_to is not None and scope.valid_to < day:
            continue
        grouped.setdefault((scope.parameter, scope.unit), []).append(scope)
    rows: list[ParameterDepth] = []
    for (parameter, unit), scopes in grouped.items():
        widths = {scope.code: scope.range_high - scope.range_low for scope in scopes}
        absolute = [scope.cmc_value for scope in scopes if scope.cmc_kind == "absolute"]
        if len(scopes) == 1:
            verdict = "single point of failure"
        elif len(scopes) == 2:
            verdict = "thin bench"
        else:
            verdict = "layered coverage"
        rows.append(
            ParameterDepth(
                parameter=parameter,
                unit=unit,
                active_scopes=len(scopes),
                covered_width=sum(widths.values(), Decimal(0)),
                widest_scope=max(widths, key=lambda code: widths[code]),
                best_cmc=min(absolute) if absolute else None,
                worst_cmc=max(absolute) if absolute else None,
                verdict=verdict,
            )
        )
    return sorted(rows, key=lambda row: (row.active_scopes, row.parameter, row.unit))


class ClaimRisk(NamedTuple):
    scope_code: str
    parameter: str
    status: str
    risk_score: int
    drivers: str
    verdict: str


def claim_risk_register(store: Store, *, as_of: str, limit: int = 20) -> list[ClaimRisk]:
    """Every scope ranked by claim risk on one score.

    Expiry pressure, overdue assessment, suspension and
    missing certificate evidence each add weight, and
    drivers name exactly which pressures apply.
    """
    if limit < 1 or limit > 200:
        raise ValidationError("limit must be between 1 and 200")
    day = parse_date("as_of", as_of)
    card = {row.scope_code: row for row in readiness_scorecard(store, as_of=as_of)}
    risks: list[ClaimRisk] = []
    for scope in list_scopes(store):
        drivers: list[str] = []
        score = 0
        if scope.status == "suspended":
            score += 50
            drivers.append("suspended")
        elif scope.status == "withdrawn":
            score += 10
            drivers.append("withdrawn")
        if scope.valid_to is not None:
            days_left = (scope.valid_to - day).days
            if days_left < 0:
                score += 40
                drivers.append("expired")
            elif days_left <= 90:
                score += 25
                drivers.append("expires within 90 days")
            elif days_left <= 365:
                score += 10
                drivers.append("expires within a year")
        row = card.get(scope.code)
        if row is not None and row.assessment_overdue_days:
            score += min(30, row.assessment_overdue_days // 10)
            drivers.append("assessment overdue")
        if row is not None and "never assessed" in row.reasons:
            score += 15
            drivers.append("never assessed")
        if not scope.certificate_ref:
            score += 10
            drivers.append("no certificate ref")
        if not scope.accrediting_body:
            score += 5
            drivers.append("no accrediting body")
        if score >= 60:
            verdict = "act before claiming"
        elif score >= 30:
            verdict = "watch closely"
        elif score > 0:
            verdict = "minor exposure"
        else:
            verdict = "clean claim"
        risks.append(
            ClaimRisk(
                scope_code=scope.code,
                parameter=scope.parameter,
                status=scope.status,
                risk_score=score,
                drivers=", ".join(drivers) or "none",
                verdict=verdict,
            )
        )
    risks.sort(key=lambda row: (-row.risk_score, row.scope_code))
    return risks[:limit]
