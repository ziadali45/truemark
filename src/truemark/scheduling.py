"""Due-date scheduling queries over instruments and open jobs."""

from dataclasses import dataclass
from datetime import date, timedelta

from truemark.errors import ValidationError
from truemark.store import Store


@dataclass(frozen=True)
class DueInstrument:
    instrument_id: int
    customer_id: int
    code: str
    description: str
    next_due_on: date
    days_until_due: int
    overdue: bool


def due_instruments(store: Store, *, as_of: date, within_days: int = 30) -> list[DueInstrument]:
    """Active instruments due on or before ``as_of + within_days``.

    Overdue instruments (due before ``as_of``) are included and flagged;
    instruments never calibrated have no due date and are reported by
    :func:`never_calibrated` instead of silently appearing here.
    """
    if within_days < 0:
        raise ValidationError(f"within_days must not be negative, got {within_days}")
    horizon = as_of + timedelta(days=within_days)
    rows = store.query_all(
        """
        SELECT id, customer_id, code, description, next_due_on
        FROM instruments
        WHERE status = 'active' AND next_due_on IS NOT NULL AND next_due_on <= ?
        ORDER BY next_due_on, code
        """,
        (horizon.isoformat(),),
    )
    result: list[DueInstrument] = []
    for row in rows:
        due = date.fromisoformat(str(row["next_due_on"]))
        result.append(
            DueInstrument(
                instrument_id=int(row["id"]),
                customer_id=int(row["customer_id"]),
                code=str(row["code"]),
                description=str(row["description"]),
                next_due_on=due,
                days_until_due=(due - as_of).days,
                overdue=due < as_of,
            )
        )
    return result


def never_calibrated(store: Store) -> list[int]:
    rows = store.query_all(
        "SELECT id FROM instruments"
        " WHERE status = 'active' AND last_calibrated_on IS NULL ORDER BY code"
    )
    return [int(row["id"]) for row in rows]
