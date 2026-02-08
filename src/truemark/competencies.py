"""Technician competency records per instrument type.

Competency is opt-in, like the actor registry: a technician with no
records may take any job (single-operator labs), but once records
exist for a technician, job assignment requires a current record for
the instrument's type. Records are append-only assessments; the
current competency is the latest assessment that has not expired.
"""

from datetime import date
from typing import NamedTuple

from truemark import records
from truemark.dates import parse_date
from truemark.errors import BlockedError, CompetencyError, ConflictError, ValidationError
from truemark.records import audit_change
from truemark.store import Store
from truemark.technicians import get_technician
from truemark.validation import require_text


class Competency(NamedTuple):
    id: int
    technician_id: int
    instrument_type: str
    level: int
    assessed_on: date
    expires_on: date
    assessor: str = ""


_COLUMNS = "id, technician_id, instrument_type, level, assessed_on, expires_on, assessor"


def record_competency(
    store: Store,
    *,
    actor: str,
    technician_id: int,
    instrument_type: str,
    level: int,
    assessed_on: str,
    expires_on: str,
    assessor: str = "",
) -> Competency:
    technician = get_technician(store, technician_id)
    if not technician.active:
        raise BlockedError(f"technician {technician.code} is inactive")
    if not 1 <= level <= 5:
        raise ValidationError("competency level must be between 1 and 5")
    assessed = parse_date("assessed_on", assessed_on)
    expires = parse_date("expires_on", expires_on)
    if expires <= assessed:
        raise ValidationError("expires_on must be after assessed_on")
    cleaned_type = require_text("instrument_type", instrument_type, max_length=64).lower()
    with store.mutation(actor) as actor:
        duplicate = store.query_one(
            "SELECT id FROM technician_competencies WHERE technician_id = ?"
            " AND instrument_type = ? AND assessed_on = ?",
            (technician_id, cleaned_type, assessed.isoformat()),
        )
        if duplicate is not None:
            raise ConflictError(
                f"{technician.code} already assessed for {cleaned_type} on {assessed}"
            )
        competency_id = records.insert_fields(
            store,
            "technician_competencies",
            {
                "technician_id": technician_id,
                "instrument_type": cleaned_type,
                "level": level,
                "assessed_on": assessed.isoformat(),
                "expires_on": expires.isoformat(),
                "assessor": assessor.strip(),
            },
        )
        detail = f"{technician.code}:{cleaned_type}:level {level} until {expires}"
        audit_change(store, actor, "competency.record", "technician", technician_id, detail)
    return records.get_record(
        store, Competency, "technician_competencies", _COLUMNS, competency_id, "competency"
    )


def list_competencies(
    store: Store, *, technician_id: int | None = None, instrument_type: str | None = None
) -> list[Competency]:
    if technician_id is not None:
        get_technician(store, technician_id)
    where, params = records.where_clause(
        [("technician_id", technician_id), ("instrument_type", instrument_type)]
    )
    return records.list_records(
        store,
        Competency,
        f"SELECT {_COLUMNS} FROM technician_competencies{where}"
        " ORDER BY technician_id, instrument_type, assessed_on",
        params,
    )


def current_competency(
    store: Store, technician_id: int, instrument_type: str, *, on: date
) -> Competency | None:
    """Latest assessment for the type that is in force on ``on``."""
    rows = records.list_records(
        store,
        Competency,
        f"SELECT {_COLUMNS} FROM technician_competencies"
        " WHERE technician_id = ? AND instrument_type = ?"
        " AND assessed_on <= ? AND expires_on >= ?"
        " ORDER BY assessed_on DESC, id DESC LIMIT 1",
        (technician_id, instrument_type.lower(), on.isoformat(), on.isoformat()),
    )
    return rows[0] if rows else None


def has_any_records(store: Store, technician_id: int) -> bool:
    row = store.query_one(
        "SELECT id FROM technician_competencies WHERE technician_id = ? LIMIT 1",
        (technician_id,),
    )
    return row is not None


def may_take(store: Store, technician_id: int, instrument_type: str, *, on: date) -> bool:
    """True when no competency records exist or one covers the type."""
    if not has_any_records(store, technician_id):
        return True
    return current_competency(store, technician_id, instrument_type, on=on) is not None


def require_competent(store: Store, technician_id: int, instrument_type: str, *, on: date) -> None:
    """Refuse assignment when records exist but none covers the type."""
    if not may_take(store, technician_id, instrument_type, on=on):
        technician = get_technician(store, technician_id)
        raise CompetencyError(
            f"technician {technician.code} has no current {instrument_type} competency on {on}"
        )
