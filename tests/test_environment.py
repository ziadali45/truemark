"""Environmental readings, procedure limits and assessment."""

from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from helpers import ACTOR, captured_json
from helpers import run_cli as run
from test_apply_procedure import make_typed_job
from test_procedure_points import add_point
from test_procedures import make_procedure
from truemark import environment, environment_limits, reports
from truemark.errors import BlockedError, ValidationError
from truemark.jobs import apply_procedure
from truemark.jobs_lifecycle import transition_job
from truemark.specs import JobStatus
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


def test_completion_blocked_outside_limits(store: Store) -> None:
    job = make_typed_job(store)
    procedure = make_procedure(store)
    add_point(store, procedure.id, "P1")
    apply_procedure(store, actor=ACTOR, job_id=job.id, procedure_id=procedure.id)
    environment_limits.set_limits(
        store, actor=ACTOR, procedure_id=procedure.id, temp_max_c="24", policy="block"
    )
    for target in (JobStatus.SCHEDULED, JobStatus.IN_PROGRESS, JobStatus.AWAITING_REVIEW):
        transition_job(store, actor=ACTOR, job_id=job.id, target=target)
    with pytest.raises(BlockedError):
        transition_job(
            store, actor=ACTOR, job_id=job.id, target=JobStatus.COMPLETED, on=date(2026, 12, 10)
        )
    record(store, temperature="30")
    with pytest.raises(BlockedError):
        transition_job(
            store, actor=ACTOR, job_id=job.id, target=JobStatus.COMPLETED, on=date(2026, 12, 10)
        )
    record(store)
    done = transition_job(
        store, actor=ACTOR, job_id=job.id, target=JobStatus.COMPLETED, on=date(2026, 12, 10)
    )
    assert done.status is JobStatus.COMPLETED


def test_environment_cli(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = lab_db
    create = (
        "procedure",
        "create",
        "--actor",
        "alice",
        "--code",
        "PROC-1",
        "--name",
        "Caliper",
        "--type",
        "caliper",
        "--required-level",
        "3",
    )
    assert run(db, *create) == 0
    capsys.readouterr()
    limits = (
        "procedure",
        "env-limits",
        "1",
        "--actor",
        "alice",
        "--temp-max",
        "24",
        "--policy",
        "block",
        "--json",
    )
    assert run(db, *limits) == 0
    assert captured_json(capsys)["env_policy"] == "block"
    record_cmd = (
        "environment",
        "record",
        "--actor",
        "alice",
        "--location",
        "lab-a",
        "--temperature",
        "26",
        "--humidity",
        "45",
        "--on",
        "2026-12-10",
        "--json",
    )
    assert run(db, *record_cmd) == 0
    assert captured_json(capsys)["temperature_c"] == "26"
    check = ("environment", "check", "--procedure", "1", "--on", "2026-12-11", "--json")
    assert run(db, *check) == 0
    payload = captured_json(capsys)
    assert payload["ok"] is False
    assert payload["violations"] == ["temperature_c 26 above maximum 24"]
    assert run(db, "environment", "latest", "--json") == 0
    assert captured_json(capsys)["location"] == "lab-a"
    assert run(db, "environment", "list") == 0
    assert "lab-a" in capsys.readouterr().out


def test_environment_reports(store: Store) -> None:
    record(store, temperature="20", humidity="40")
    record(store, temperature="22", humidity="50")
    summary = reports.environment_summary(store)
    assert len(summary) == 1
    entry = summary[0]
    assert entry.location == "lab-a"
    assert entry.readings == 2
    assert entry.temperature_avg_c == Decimal("21.00")
    assert entry.humidity_max_pct == Decimal(50)
    history = reports.condition_history(store, start=date(2026, 12, 1), end=date(2026, 12, 31))
    assert len(history) == 2
    empty = reports.condition_history(store, start=date(2026, 11, 1), end=date(2026, 11, 30))
    assert empty == []
