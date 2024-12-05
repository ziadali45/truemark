"""Environmental readings, procedure limits and assessment."""

from datetime import date
from decimal import Decimal

import pytest

from helpers import ACTOR
from test_procedures import make_procedure
from truemark import environment, environment_limits
from truemark.errors import ValidationError
from truemark.store import Store


def record(store: Store, temperature: str = "21.5", humidity: str = "45") -> None:
    environment.record_reading(
        store,
        actor=ACTOR,
        location="lab-a",
        temperature_c=temperature,
        humidity_pct=humidity,
        recorded_on="2026-12-10",
    )


def test_reading_recorded_and_latest(store: Store) -> None:
    record(store)
    record(store, temperature="22.0")
    latest = environment.latest_reading(store, location="lab-a")
    assert latest is not None
    assert latest.temperature_c == Decimal("22.0")
    assert latest.humidity_pct == Decimal(45)
    assert len(environment.list_readings(store)) == 2
    assert environment.latest_reading(store, location="lab-b") is None


def test_reading_bounds_refused(store: Store) -> None:
    with pytest.raises(ValidationError):
        record(store, humidity="101")
    with pytest.raises(ValidationError):
        record(store, temperature="-60")
    with pytest.raises(ValidationError):
        record(store, temperature="warm")


def test_limits_and_assessment(store: Store) -> None:
    procedure = make_procedure(store)
    procedure = environment_limits.set_limits(
        store,
        actor=ACTOR,
        procedure_id=procedure.id,
        temp_min_c="20",
        temp_max_c="24",
        humidity_max_pct="60",
        policy="block",
    )
    assert procedure.env_policy == "block"
    assert procedure.temp_min_c == Decimal(20)
    missing = environment_limits.assess(store, procedure, on=date(2026, 12, 11))
    assert not missing.ok
    record(store, temperature="26", humidity="70")
    hot = environment_limits.assess(store, procedure, on=date(2026, 12, 11))
    assert not hot.ok
    assert len(hot.violations) == 2
    assert "temperature_c 26 above maximum 24" in hot.violations
    record(store)
    fine = environment_limits.assess(store, procedure, on=date(2026, 12, 11))
    assert fine.ok


def test_limits_validation(store: Store) -> None:
    procedure = make_procedure(store)
    with pytest.raises(ValidationError):
        environment_limits.set_limits(
            store, actor=ACTOR, procedure_id=procedure.id, temp_min_c="25", temp_max_c="20"
        )
    with pytest.raises(ValidationError):
        environment_limits.set_limits(store, actor=ACTOR, procedure_id=procedure.id, policy="shout")
