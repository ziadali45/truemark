"""Participant results, scoring and corrective-action linkage."""

from decimal import Decimal
from typing import NamedTuple

from truemark import records
from truemark.dates import parse_date
from truemark.errors import BlockedError, ConflictError
from truemark.nonconformances import open_nonconformance, parse_severity
from truemark.proficiency import _RESULT_COLUMNS, PtResult, get_round
from truemark.proficiency_stats import outlier_flags, score_result
from truemark.pt_participants import participant_fields
from truemark.specs import Severity
from truemark.store import Store
from truemark.validation import (
    decimal_text,
    parse_decimal,
    parse_non_negative_decimal,
    require_code,
    require_text,
)


class ScoredResult(NamedTuple):
    participant_code: str
    participant_name: str
    is_own_lab: bool
    value: Decimal
    uncertainty: Decimal
    z_score: Decimal
    en_number: Decimal
    verdict: str
    en_satisfactory: bool
    outlier: bool
    corrective_action: str
    nonconformance_id: int | None


def record_result(
    store: Store,
    *,
    actor: str,
    round_id: int,
    participant_code: str,
    value: str,
    uncertainty: str,
    reported_on: str,
    participant_name: str = "",
    is_own_lab: bool = False,
) -> PtResult:
    code = require_code("participant_code", participant_code)
    measured = parse_decimal("value", value)
    expanded = parse_non_negative_decimal("uncertainty", uncertainty)
    reported = parse_date("reported_on", reported_on)
    with store.mutation(actor) as actor:
        pt_round = get_round(store, round_id)
        if pt_round.status != "open":
            raise BlockedError(f"PT round {pt_round.code} is {pt_round.status}, not open")
        duplicate = store.query_one(
            "SELECT id FROM pt_results WHERE round_id = ? AND participant_code = ?",
            (round_id, code),
        )
        if duplicate is not None:
            raise ConflictError(f"participant {code} already reported in {pt_round.code}")
        result_id = records.insert_fields(
            store,
            "pt_results",
            {
                **participant_fields(round_id, code, participant_name, is_own_lab),
                "value": decimal_text(measured),
                "uncertainty": decimal_text(expanded),
                "reported_on": reported.isoformat(),
            },
        )
        records.audit_change(
            store, actor, "pt_result.record", "pt_round", round_id, f"{pt_round.code}:{code}"
        )
    return records.get_record(
        store, PtResult, "pt_results", _RESULT_COLUMNS, result_id, "PT result"
    )


def raise_nonconformance_by_severity(
    store: Store,
    actor: str,
    result_id: int,
    job_id: int,
    code: str,
    opened_on: str,
    severity: str | None = None,
) -> PtResult:
    """Raise an NC from a PT result, severity named or major by default."""
    return raise_nonconformance(
        store,
        actor=actor,
        result_id=result_id,
        job_id=job_id,
        code=code,
        opened_on=opened_on,
        severity=parse_severity(severity or "major"),
    )


def list_results(store: Store, round_id: int) -> list[PtResult]:
    get_round(store, round_id)
    return records.list_records(
        store,
        PtResult,
        f"SELECT {_RESULT_COLUMNS} FROM pt_results WHERE round_id = ? ORDER BY participant_code",
        (round_id,),
    )


def scored_results(store: Store, round_id: int) -> list[ScoredResult]:
    pt_round = get_round(store, round_id)
    results = list_results(store, round_id)
    flags = outlier_flags([r.value for r in results])
    scored: list[ScoredResult] = []
    for result, outlier in zip(results, flags, strict=True):
        score = score_result(
            value=result.value,
            assigned=pt_round.assigned_value,
            sigma_pt=pt_round.sigma_pt,
            lab_uncertainty=result.uncertainty,
            assigned_uncertainty=pt_round.assigned_uncertainty,
        )
        scored.append(
            ScoredResult(
                participant_code=result.participant_code,
                participant_name=result.participant_name,
                is_own_lab=result.is_own_lab,
                value=result.value,
                uncertainty=result.uncertainty,
                z_score=score.z_score,
                en_number=score.en_number,
                verdict=score.verdict.value,
                en_satisfactory=score.en_satisfactory,
                outlier=outlier,
                corrective_action=result.corrective_action,
                nonconformance_id=result.nonconformance_id,
            )
        )
    return scored


def set_corrective_action(store: Store, *, actor: str, result_id: int, action: str) -> PtResult:
    cleaned = require_text("corrective_action", action, max_length=1000)
    with store.mutation(actor) as actor:
        result = records.get_record(
            store, PtResult, "pt_results", _RESULT_COLUMNS, result_id, "PT result"
        )
        store.execute(
            "UPDATE pt_results SET corrective_action = ? WHERE id = ?", (cleaned, result_id)
        )
        records.audit_change(
            store,
            actor,
            "pt_result.corrective_action",
            "pt_round",
            result.round_id,
            result.participant_code,
        )
    return records.get_record(
        store, PtResult, "pt_results", _RESULT_COLUMNS, result_id, "PT result"
    )


def raise_nonconformance(
    store: Store,
    *,
    actor: str,
    result_id: int,
    job_id: int,
    code: str,
    opened_on: str,
    severity: Severity = Severity.MAJOR,
) -> PtResult:
    """Link an unsatisfactory own-lab result to a nonconformance.

    The nonconformance is raised on a real job (the NC register is
    job-scoped) and linked back to the PT result in one transaction,
    so the corrective-action trail cannot half-exist.
    """
    with store.mutation(actor) as actor:
        result = records.get_record(
            store, PtResult, "pt_results", _RESULT_COLUMNS, result_id, "PT result"
        )
        if result.nonconformance_id is not None:
            raise ConflictError(f"PT result {result.participant_code} already linked to an NC")
        pt_round = get_round(store, result.round_id)
        scored = {s.participant_code: s for s in scored_results(store, result.round_id)}
        verdict = scored[result.participant_code].verdict
        if verdict == "satisfactory":
            raise BlockedError(
                f"participant {result.participant_code} is satisfactory; no NC needed"
            )
        description = (
            f"PT round {pt_round.code} ({pt_round.measurand}): participant"
            f" {result.participant_code} verdict {verdict},"
            f" z={scored[result.participant_code].z_score}"
        )
        nc = open_nonconformance(
            store,
            actor=actor,
            opened_on=opened_on,
            description=description,
            severity=severity,
            code=code,
            job_id=job_id,
        )
        store.execute(
            "UPDATE pt_results SET nonconformance_id = ? WHERE id = ?", (nc.id, result_id)
        )
        records.audit_change(
            store, actor, "pt_result.nonconformance", "pt_round", result.round_id, code
        )
    return records.get_record(
        store, PtResult, "pt_results", _RESULT_COLUMNS, result_id, "PT result"
    )
