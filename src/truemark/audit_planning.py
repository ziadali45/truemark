"""Risk-based annual audit programme planning.

Each programme entry covers one area (and optionally one clause
and branch) for a year. Risk sets the audit frequency: critical
areas are audited monthly, low-risk areas once a year. The
planned schedule expands an entry into concrete dates, and the
coverage report compares planned areas/clauses against audits
actually completed, so uncovered areas are visible by name.
"""

from datetime import date
from typing import NamedTuple

from truemark.branches import require_active_branch
from truemark.dates import add_months, parse_date
from truemark.errors import ConflictError, ValidationError
from truemark.records import audit_change, from_row, insert_fields
from truemark.store import Store
from truemark.validation import optional_text, require_choice, require_text

RISK_FREQUENCY_MONTHS = {"critical": 1, "high": 3, "medium": 6, "low": 12}
ENTRY_STATUSES = ("planned", "scheduled", "completed", "cancelled")


class ProgrammeEntry(NamedTuple):
    id: int
    year: int
    area: str
    clause: str
    branch_id: int | None
    risk: str
    frequency_months: int
    owner: str
    status: str
    first_planned_on: date
    created_by: str


def frequency_for_risk(risk: str) -> int:
    require_choice("risk", risk, tuple(RISK_FREQUENCY_MONTHS))
    return RISK_FREQUENCY_MONTHS[risk]


def audits_per_year(entry: ProgrammeEntry) -> int:
    return 12 // entry.frequency_months


def planned_dates(entry: ProgrammeEntry) -> list[date]:
    """Every planned audit date for the entry within its year."""
    dates: list[date] = []
    current = entry.first_planned_on
    while current.year == entry.year:
        dates.append(current)
        current = add_months(current, entry.frequency_months)
    return dates


def create_entry(
    store: Store,
    *,
    actor: str,
    year: int,
    area: str,
    risk: str,
    owner: str,
    first_planned_on: str,
    clause: str = "",
    branch_id: int | None = None,
    frequency_months: int | None = None,
) -> ProgrammeEntry:
    first = parse_date("first_planned_on", first_planned_on)
    if first.year != year:
        raise ValidationError("first_planned_on must fall inside the programme year")
    frequency = frequency_for_risk(risk) if frequency_months is None else frequency_months
    if frequency not in (1, 2, 3, 4, 6, 12):
        raise ValidationError("frequency_months must divide the year: 1, 2, 3, 4, 6 or 12")
    if frequency > frequency_for_risk(risk):
        raise ValidationError(
            f"{risk} risk areas must be audited at least every {frequency_for_risk(risk)} months"
        )
    cleaned_area = require_text("area", area, max_length=120)
    cleaned_clause = optional_text("clause", clause, max_length=64)
    if branch_id is not None:
        require_active_branch(store, branch_id)
    with store.mutation(actor) as actor:
        clash = store.query_one(
            "SELECT id FROM audit_programme_entries WHERE year = ? AND area = ?"
            " AND clause = ? AND branch_id IS ?",
            (year, cleaned_area, cleaned_clause, branch_id),
        )
        if clash is not None:
            raise ConflictError(f"programme already covers {cleaned_area} in {year}")
        entry_id = insert_fields(
            store,
            "audit_programme_entries",
            {
                "year": year,
                "area": cleaned_area,
                "clause": cleaned_clause,
                "branch_id": branch_id,
                "risk": risk,
                "frequency_months": frequency,
                "owner": require_text("owner", owner, max_length=120),
                "first_planned_on": first.isoformat(),
                "created_by": actor,
            },
        )
        audit_change(
            store,
            actor,
            "audit.programme_entry",
            "audit_programme",
            entry_id,
            f"{year} {cleaned_area} {risk} every {frequency} months",
        )
    return ProgrammeEntry(
        id=entry_id,
        year=year,
        area=cleaned_area,
        clause=cleaned_clause,
        branch_id=branch_id,
        risk=risk,
        frequency_months=frequency,
        owner=owner.strip(),
        status="planned",
        first_planned_on=first,
        created_by=actor,
    )


def list_entries(store: Store, *, year: int) -> list[ProgrammeEntry]:
    rows = store.query_all(
        "SELECT id, year, area, clause, branch_id, risk, frequency_months,"
        " owner, status, first_planned_on, created_by"
        " FROM audit_programme_entries WHERE year = ?"
        " ORDER BY first_planned_on, area, clause",
        (year,),
    )
    return [from_row(ProgrammeEntry, row) for row in rows]
