"""Competency coverage forecast: when coverage falls off a cliff.

coverage_gaps answers who is short today. Planning needs the date
each instrument type drops below two competent technicians (the
single-point-of-failure line) and below one (work cannot be
assigned at all), because renewals and training take weeks to
arrange. The forecast walks each type's current competencies in
expiry order: coverage holds until the day after an expiry, so the
cliff date is derived, not guessed. A type already below a line
reports that line as crossed at ``as_of`` rather than inventing a
past date.

The renewal list ranks individual expiries by urgency: sole
holders first, then soonest expiry, so the training plan starts
where a single lapse closes a service line.
"""

from datetime import date, timedelta
from typing import NamedTuple

from truemark.competencies import current_competency, list_competencies
from truemark.dates import parse_date
from truemark.errors import ValidationError
from truemark.store import Store
from truemark.technicians import list_technicians


class CoverageCliff(NamedTuple):
    instrument_type: str
    competent_now: int
    drops_below_two_on: date | None
    drops_below_one_on: date | None
    next_expiry_on: date | None


class RenewalDue(NamedTuple):
    technician_code: str
    instrument_type: str
    level: int
    expires_on: date
    days_left: int
    sole_holder: bool


def _current_by_type(store: Store, on: date) -> dict[str, list[tuple[str, int, date]]]:
    """(technician code, level, expires) per type, expiry order."""
    types = sorted({record.instrument_type for record in list_competencies(store)})
    active = [tech for tech in list_technicians(store) if tech.active]
    by_type: dict[str, list[tuple[str, int, date]]] = {}
    for instrument_type in types:
        holders: list[tuple[str, int, date]] = []
        for tech in active:
            current = current_competency(store, tech.id, instrument_type, on=on)
            if current is not None:
                holders.append((tech.code, current.level, current.expires_on))
        by_type[instrument_type] = sorted(holders, key=lambda holder: (holder[2], holder[0]))
    return by_type


def coverage_cliffs(store: Store, *, as_of: str) -> list[CoverageCliff]:
    """Per type, when competent coverage drops below two and below one.

    Coverage counts a competency through its expiry date, so the
    drop lands the following day. ``None`` means the line is never
    crossed by expiry alone within the recorded competencies
    (only possible when the line is already crossed is reported as
    ``as_of`` instead).
    """
    on = parse_date("as_of", as_of)
    cliffs: list[CoverageCliff] = []
    for instrument_type, holders in _current_by_type(store, on).items():
        count = len(holders)

        def drop_below(
            line: int,
            holders: list[tuple[str, int, date]] = holders,
            count: int = count,
        ) -> date | None:
            if count < line:
                return on
            # The (count - line + 1)-th expiry is the one that
            # takes coverage under the line.
            return holders[count - line][2] + timedelta(days=1)

        cliffs.append(
            CoverageCliff(
                instrument_type=instrument_type,
                competent_now=count,
                drops_below_two_on=drop_below(2),
                drops_below_one_on=drop_below(1),
                next_expiry_on=holders[0][2] if holders else None,
            )
        )
    return sorted(
        cliffs,
        key=lambda cliff: (cliff.drops_below_one_on or date.max, cliff.instrument_type),
    )


def renewals_due(store: Store, *, as_of: str, within_days: int = 90) -> list[RenewalDue]:
    """Competencies expiring inside the window, sole holders first."""
    on = parse_date("as_of", as_of)
    if isinstance(within_days, bool) or not isinstance(within_days, int) or within_days < 0:
        raise ValidationError(f"within_days must be a non-negative integer, got {within_days!r}")
    horizon = on + timedelta(days=within_days)
    due: list[RenewalDue] = []
    for instrument_type, holders in _current_by_type(store, on).items():
        for code, level, expires_on in holders:
            if expires_on > horizon:
                continue
            due.append(
                RenewalDue(
                    technician_code=code,
                    instrument_type=instrument_type,
                    level=level,
                    expires_on=expires_on,
                    days_left=(expires_on - on).days,
                    sole_holder=len(holders) == 1,
                )
            )
    return sorted(due, key=lambda row: (not row.sole_holder, row.expires_on, row.technician_code))


def coverage_at(store: Store, *, as_of: str, horizon_days: int) -> dict[str, int]:
    """Competent headcount per type at ``as_of + horizon_days``.

    The planning snapshot: types absent from the result have no
    recorded competencies at all, which is a different problem
    from coverage expiring and is reported by coverage_gaps.
    """
    on = parse_date("as_of", as_of)
    if isinstance(horizon_days, bool) or not isinstance(horizon_days, int) or horizon_days < 0:
        raise ValidationError(f"horizon_days must be a non-negative integer, got {horizon_days!r}")
    future = on + timedelta(days=horizon_days)
    return {
        instrument_type: sum(1 for _code, _level, expires in holders if expires >= future)
        for instrument_type, holders in _current_by_type(store, on).items()
    }
