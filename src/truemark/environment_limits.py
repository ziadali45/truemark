"""Per-procedure environmental limits and condition assessment.

A procedure may state temperature and humidity limits and a policy:
``off`` never checks, ``warn`` records violations in the audit trail
but allows completion, ``block`` refuses completion while the latest
reading on or before the completion day is missing or outside the
limits. Limits are exact Decimals; an unset bound is not checked.
"""

from datetime import date
from decimal import Decimal
from typing import NamedTuple

from truemark.environment import EnvironmentReading, bounded, latest_reading
from truemark.errors import ValidationError
from truemark.procedures import get_procedure
from truemark.records import audit_change
from truemark.specs import Procedure
from truemark.store import Store
from truemark.validation import decimal_text

POLICIES = ("off", "warn", "block")


class ConditionAssessment(NamedTuple):
    reading: EnvironmentReading | None
    violations: tuple[str, ...]

    @property
    def ok(self) -> bool:
        return self.reading is not None and not self.violations


def parse_policy(value: str) -> str:
    cleaned = value.strip().lower()
    if cleaned not in POLICIES:
        raise ValidationError(f"env_policy must be one of: {', '.join(POLICIES)}; got {value!r}")
    return cleaned


def _optional_bound(field: str, value: str | None, low: Decimal, high: Decimal) -> Decimal | None:
    return bounded(field, value, low, high) if value is not None else None


def _require_ordered(label: str, low: Decimal | None, high: Decimal | None) -> None:
    if low is not None and high is not None and low > high:
        raise ValidationError(f"{label} minimum {low} exceeds maximum {high}")


def _text_or_none(value: Decimal | None) -> str | None:
    return decimal_text(value) if value is not None else None


def set_limits(
    store: Store,
    *,
    actor: str,
    procedure_id: int,
    temp_min_c: str | None = None,
    temp_max_c: str | None = None,
    humidity_min_pct: str | None = None,
    humidity_max_pct: str | None = None,
    policy: str = "warn",
) -> Procedure:
    """State a procedure's environmental limits and completion policy."""
    policy = parse_policy(policy)
    temp_low = _optional_bound("temp_min_c", temp_min_c, Decimal(-50), Decimal(80))
    temp_high = _optional_bound("temp_max_c", temp_max_c, Decimal(-50), Decimal(80))
    humidity_low = _optional_bound("humidity_min_pct", humidity_min_pct, Decimal(0), Decimal(100))
    humidity_high = _optional_bound("humidity_max_pct", humidity_max_pct, Decimal(0), Decimal(100))
    _require_ordered("temperature", temp_low, temp_high)
    _require_ordered("humidity", humidity_low, humidity_high)
    with store.mutation(actor) as actor:
        procedure = get_procedure(store, procedure_id)
        store.execute(
            "UPDATE procedures SET temp_min_c = ?, temp_max_c = ?,"
            " humidity_min_pct = ?, humidity_max_pct = ?, env_policy = ? WHERE id = ?",
            (
                _text_or_none(temp_low),
                _text_or_none(temp_high),
                _text_or_none(humidity_low),
                _text_or_none(humidity_high),
                policy,
                procedure_id,
            ),
        )
        audit_change(
            store,
            actor,
            "procedure.env_limits",
            "procedure",
            procedure_id,
            f"{procedure.code}:{policy}",
        )
    return get_procedure(store, procedure_id)


def violations_for(procedure: Procedure, reading: EnvironmentReading) -> tuple[str, ...]:
    """Each limit the reading breaks, named with both values."""
    checks = (
        ("temperature_c", reading.temperature_c, procedure.temp_min_c, procedure.temp_max_c),
        (
            "humidity_pct",
            reading.humidity_pct,
            procedure.humidity_min_pct,
            procedure.humidity_max_pct,
        ),
    )
    found: list[str] = []
    for field, value, low, high in checks:
        if low is not None and value < low:
            found.append(f"{field} {value} below minimum {low}")
        if high is not None and value > high:
            found.append(f"{field} {value} above maximum {high}")
    return tuple(found)


def assess(
    store: Store, procedure: Procedure, *, on: date, location: str | None = None
) -> ConditionAssessment:
    """Latest reading by ``on`` judged against the procedure's limits."""
    reading = latest_reading(store, location=location, on_or_before=on)
    if reading is None:
        return ConditionAssessment(reading=None, violations=("no environment reading recorded",))
    return ConditionAssessment(reading=reading, violations=violations_for(procedure, reading))
