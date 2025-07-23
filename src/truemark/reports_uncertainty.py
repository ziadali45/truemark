"""Uncertainty reports: budget register and understated point uncertainty."""

import sqlite3
from decimal import Decimal
from typing import NamedTuple

from truemark.budgets import list_components, procedure_budget
from truemark.errors import BlockedError
from truemark.procedures import list_procedures
from truemark.records import row_int, row_text
from truemark.store import Store


class BudgetRegisterEntry(NamedTuple):
    procedure_code: str
    instrument_type: str
    components: int
    unit: str
    combined_uncertainty: Decimal | None
    expanded_uncertainty: Decimal | None
    dominant_component: str
    budget_error: str = ""


def budget_register(store: Store) -> list[BudgetRegisterEntry]:
    """Every procedure with its budget summary; no budget shows blanks.

    The dominant component is the largest variance share, which is
    where improvement effort pays off first. Procedures whose points
    use mixed units cannot have one budget and show their component
    count with blank uncertainties rather than a wrong number, and
    ``budget_error`` states why — a blank row is never silent.
    """
    entries: list[BudgetRegisterEntry] = []
    for procedure in list_procedures(store):
        stored = list_components(store, procedure.id)
        blank = BudgetRegisterEntry(
            procedure_code=procedure.code,
            instrument_type=procedure.instrument_type,
            components=len(stored),
            unit="",
            combined_uncertainty=None,
            expanded_uncertainty=None,
            dominant_component="",
        )
        if not stored:
            entries.append(blank)
            continue
        try:
            budget = procedure_budget(store, procedure.id)
        except BlockedError as error:
            entries.append(blank._replace(budget_error=error.message))
            continue
        result = budget.result
        dominant = max(result.components, key=lambda c: result.variance_share(c))
        entries.append(
            blank._replace(
                unit=budget.unit,
                combined_uncertainty=result.combined,
                expanded_uncertainty=result.expanded_reported,
                dominant_component=dominant.name,
            )
        )
    return entries


class UnderstatedPoint(NamedTuple):
    job_code: str
    job_status: str
    label: str
    unit: str
    point_uncertainty: Decimal
    budget_expanded_uncertainty: Decimal
    procedure_code: str


class UnassessablePoint(NamedTuple):
    job_code: str
    label: str
    procedure_code: str
    reason: str


def _open_point_rows(store: Store) -> list[sqlite3.Row]:
    """Points on open jobs that follow a procedure, in report order."""
    return store.query_all(
        """
        SELECT j.code AS job_code, j.status AS job_status, mp.label, mp.unit,
               mp.uncertainty AS point_uncertainty, p.code AS procedure_code,
               j.procedure_id
        FROM measurement_points mp
        JOIN calibration_jobs j ON j.id = mp.job_id
        JOIN procedures p ON p.id = j.procedure_id
        WHERE j.status NOT IN ('completed', 'cancelled')
        ORDER BY j.code, mp.label
        """
    )


class _BudgetState(NamedTuple):
    expanded: Decimal | None
    reason: str


def _budget_states(store: Store, rows: list[sqlite3.Row]) -> dict[int, _BudgetState]:
    """Expanded uncertainty per procedure, or the refusal reason.

    Computed once per procedure however many points reference it;
    a procedure with no components and one whose budget is refused
    both carry a reason, never a silent blank.
    """
    states: dict[int, _BudgetState] = {}
    for row in rows:
        procedure_id = row_int(row, "procedure_id")
        if procedure_id in states:
            continue
        try:
            budget = procedure_budget(store, procedure_id)
        except BlockedError as error:
            states[procedure_id] = _BudgetState(None, error.message)
        else:
            states[procedure_id] = _BudgetState(budget.result.expanded_reported, "")
    return states


def understated_points(store: Store) -> list[UnderstatedPoint]:
    """Open-job points claiming less uncertainty than the budget supports.

    A point uncertainty below the procedure budget's expanded
    uncertainty means the decision on that point rests on an
    understated interval. Completed and cancelled jobs are history
    and excluded; their certificates carry the snapshot. Points
    whose budget cannot be computed are reported separately by
    ``unassessable_points`` rather than silently skipped here.
    """
    rows = _open_point_rows(store)
    states = _budget_states(store, rows)
    flagged: list[UnderstatedPoint] = []
    for row in rows:
        expanded = states[row_int(row, "procedure_id")].expanded
        point_uncertainty = Decimal(row_text(row, "point_uncertainty"))
        if expanded is not None and point_uncertainty < expanded:
            flagged.append(
                UnderstatedPoint(
                    job_code=row_text(row, "job_code"),
                    job_status=row_text(row, "job_status"),
                    label=row_text(row, "label"),
                    unit=row_text(row, "unit"),
                    point_uncertainty=point_uncertainty,
                    budget_expanded_uncertainty=expanded,
                    procedure_code=row_text(row, "procedure_code"),
                )
            )
    return flagged


def unassessable_points(store: Store) -> list[UnassessablePoint]:
    """Open-job points whose procedure budget cannot be computed.

    ``understated_points`` can only judge points with a computable
    budget; these are the rest, named with the refusal reason so a
    mixed-unit or component-less procedure is fixed, not skipped.
    """
    rows = _open_point_rows(store)
    states = _budget_states(store, rows)
    return [
        UnassessablePoint(
            job_code=row_text(row, "job_code"),
            label=row_text(row, "label"),
            procedure_code=row_text(row, "procedure_code"),
            reason=states[row_int(row, "procedure_id")].reason,
        )
        for row in rows
        if states[row_int(row, "procedure_id")].reason
    ]
