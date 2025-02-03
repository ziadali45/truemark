"""Branch-level reporting and consolidation.

Every figure is counted from the branch-scoped rows themselves;
unscoped rows (NULL branch) are reported as their own line in the
consolidation so totals always reconcile with the whole lab.
"""

from datetime import date
from typing import NamedTuple

from truemark import records
from truemark.branches import get_branch
from truemark.dates import parse_date
from truemark.errors import ValidationError
from truemark.store import Store


class BranchSummary(NamedTuple):
    branch_id: int | None
    branch_code: str
    technicians: int
    standards: int
    open_jobs: int
    completed_jobs: int
    overdue_jobs: int
    open_job_value_cents: int
    transfers_in_transit: int


class OverdueTransfer(NamedTuple):
    code: str
    entity_kind: str
    entity_code: str
    from_branch_code: str
    to_branch_code: str
    dispatched_on: date
    expected_on: date | None
    days_in_transit: int


def _summary_row(store: Store, branch_id: int | None, as_of: date) -> BranchSummary:
    code = get_branch(store, branch_id).code if branch_id is not None else "UNSCOPED"
    row = records.require_row(
        store,
        """
        SELECT
          (SELECT COUNT(*) FROM technicians t WHERE t.branch_id IS ? AND t.active = 1)
            AS technicians,
          (SELECT COUNT(*) FROM reference_standards s
             WHERE s.branch_id IS ? AND s.active = 1) AS standards,
          (SELECT COUNT(*) FROM calibration_jobs j WHERE j.branch_id IS ?
             AND j.status NOT IN ('completed', 'cancelled')) AS open_jobs,
          (SELECT COUNT(*) FROM calibration_jobs j WHERE j.branch_id IS ?
             AND j.status = 'completed') AS completed_jobs,
          (SELECT COUNT(*) FROM calibration_jobs j WHERE j.branch_id IS ?
             AND j.status NOT IN ('completed', 'cancelled')
             AND j.promised_on IS NOT NULL AND j.promised_on < ?) AS overdue_jobs,
          (SELECT COALESCE(SUM(j.price_cents), 0) FROM calibration_jobs j
             WHERE j.branch_id IS ?
             AND j.status NOT IN ('completed', 'cancelled')) AS open_value,
          (SELECT COUNT(*) FROM branch_transfers tr
             WHERE tr.to_branch_id IS ? AND tr.status = 'in_transit') AS in_transit
        """,
        (branch_id,) * 5 + (as_of.isoformat(), branch_id, branch_id),
        "branch summary query returned no row",
    )
    return BranchSummary(
        branch_id=branch_id,
        branch_code=code,
        technicians=int(row["technicians"]),
        standards=int(row["standards"]),
        open_jobs=int(row["open_jobs"]),
        completed_jobs=int(row["completed_jobs"]),
        overdue_jobs=int(row["overdue_jobs"]),
        open_job_value_cents=int(row["open_value"]),
        transfers_in_transit=int(row["in_transit"]),
    )


def branch_summary(store: Store, branch_id: int, *, as_of: str) -> BranchSummary:
    return _summary_row(store, branch_id, parse_date("as_of", as_of))


def consolidation(store: Store, *, as_of: str) -> list[BranchSummary]:
    """One row per branch plus the unscoped remainder, code order."""
    day = parse_date("as_of", as_of)
    ids = [int(r["id"]) for r in store.query_all("SELECT id FROM branches ORDER BY code")]
    return [_summary_row(store, branch_id, day) for branch_id in ids] + [
        _summary_row(store, None, day)
    ]


def overdue_transfers(store: Store, *, as_of: str, min_days: int = 3) -> list[OverdueTransfer]:
    day = parse_date("as_of", as_of)
    if isinstance(min_days, bool) or min_days < 0:
        raise ValidationError(f"min_days must not be negative, got {min_days}")
    rows = store.query_all(
        """
        SELECT tr.code, tr.entity_kind, tr.dispatched_on, tr.expected_on,
               COALESCE(s.code, i.code) AS entity_code,
               fb.code AS from_code, tb.code AS to_code
        FROM branch_transfers tr
        LEFT JOIN reference_standards s ON s.id = tr.standard_id
        LEFT JOIN instruments i ON i.id = tr.instrument_id
        JOIN branches fb ON fb.id = tr.from_branch_id
        JOIN branches tb ON tb.id = tr.to_branch_id
        WHERE tr.status = 'in_transit'
          AND (julianday(?) - julianday(tr.dispatched_on)) >= ?
        ORDER BY tr.dispatched_on, tr.code
        """,
        (day.isoformat(), min_days),
    )
    return [
        OverdueTransfer(
            code=str(r["code"]),
            entity_kind=str(r["entity_kind"]),
            entity_code=str(r["entity_code"]),
            from_branch_code=str(r["from_code"]),
            to_branch_code=str(r["to_code"]),
            dispatched_on=date.fromisoformat(str(r["dispatched_on"])),
            expected_on=(date.fromisoformat(str(r["expected_on"])) if r["expected_on"] else None),
            days_in_transit=(day - date.fromisoformat(str(r["dispatched_on"]))).days,
        )
        for r in rows
    ]
