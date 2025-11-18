"""Pure-function and validation refusals for coverage depth."""

import json
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from helpers import ACTOR, make_technician
from truemark.audit_chain import FORMAT, VERSION
from truemark.audit_verify import read_export
from truemark.competencies import list_competencies, record_competency
from truemark.drift import DriftReading
from truemark.drift_watchlist import summarise
from truemark.errors import BlockedError, ConflictError, ValidationError
from truemark.monte_carlo import analytic_combined, propagate_normal
from truemark.objectives import create_objective
from truemark.objectives_measure import compute_measurement
from truemark.store import Store


def test_monte_carlo_refusals() -> None:
    base = {"estimate": Decimal("10"), "components": [Decimal("0.1")]}
    with pytest.raises(ValidationError, match="at least 1000 trials"):
        propagate_normal(trials=10, **base)
    with pytest.raises(ValidationError, match="at least one component"):
        propagate_normal(estimate=Decimal("10"), components=[])
    with pytest.raises(ValidationError, match="must not be negative"):
        propagate_normal(estimate=Decimal("10"), components=[Decimal("-0.1")])
    with pytest.raises(ValidationError, match="between 0 and 1"):
        propagate_normal(coverage=Decimal("1"), **base)
    with pytest.raises(ValidationError, match="at least one component"):
        analytic_combined([])


def _reading(on: date, deviation: str) -> DriftReading:
    return DriftReading(
        job_code="JOB-D",
        completed_on=on,
        label="P1",
        nominal=Decimal("10"),
        unit="mm",
        as_found_deviation=Decimal(deviation),
        as_left_deviation=None,
        tolerance_plus=Decimal("0.5"),
        tolerance_minus=Decimal("0.5"),
    )


def test_drift_summary_edges() -> None:
    single = summarise(1, "INST-1", [_reading(date(2026, 1, 1), "0.1")])
    assert single.drift_per_month is None and single.months_to_breach is None
    assert single.stdev_deviation == 0
    falling = summarise(
        1, "INST-1", [_reading(date(2026, 1, 1), "0.1"), _reading(date(2026, 3, 1), "-0.6")]
    )
    assert falling.months_to_breach == 0
    assert falling.out_of_control >= 1
    flat = summarise(
        1, "INST-1", [_reading(date(2026, 1, 1), "0.1"), _reading(date(2026, 3, 1), "0.1")]
    )
    assert flat.drift_per_month == 0 and flat.months_to_breach is None


def _export_payload() -> dict[str, object]:
    return {
        "format": FORMAT,
        "version": VERSION,
        "batch_code": "B1",
        "entry_count": 0,
        "filter": {},
        "chain_head": "abc",
        "seal": {"algorithm": "hmac-sha256", "signature": ""},
        "entries": [],
        "exported_at": "2026-12-25T00:00:00Z",
        "exported_by": "alice",
        "first_id": None,
        "last_id": None,
    }


def test_audit_export_shape_refusals(tmp_path: Path) -> None:
    path = tmp_path / "export.json"
    mutations: list[tuple[str, object, str]] = [
        ("version", 999, "unsupported audit export version"),
        ("entry_count", -1, "non-negative integer"),
        ("entries", {}, "entries must be a list"),
        ("batch_code", 7, "must be text"),
        ("seal", {"algorithm": "x"}, "seal must hold exactly"),
    ]
    for field, value, message in mutations:
        payload = _export_payload()
        payload[field] = value
        path.write_text(json.dumps(payload), encoding="utf-8")
        with pytest.raises(ValidationError, match=message):
            read_export(path)
    payload = _export_payload()
    path.write_text(json.dumps(payload), encoding="utf-8")
    assert read_export(path)["batch_code"] == "B1"


def _objective(store: Store, code: str, kind: str, target: str, threshold: str) -> int:
    objective = create_objective(
        store,
        actor=ACTOR,
        code=code,
        name=code,
        metric_kind=kind,
        direction="higher",
        target_value=target,
        threshold_value=threshold,
        period="monthly",
        owner="qm",
    )
    return objective.id


def test_objective_and_competency_refusals(store: Store) -> None:
    period = {"actor": ACTOR, "start_on": "2026-01-01", "end_on": "2026-01-31"}
    manual_id = _objective(store, "OBJ-M", "manual", "10", "5")
    with pytest.raises(BlockedError, match="is manual"):
        compute_measurement(store, objective_id=manual_id, recorded_on="2026-02-01", **period)
    on_time_id = _objective(store, "OBJ-T", "on_time_pct", "95", "90")
    with pytest.raises(BlockedError, match="no promised jobs"):
        compute_measurement(store, objective_id=on_time_id, recorded_on="2026-02-01", **period)
    technician = make_technician(store, code="TECH-C")
    fields = {
        "actor": ACTOR,
        "technician_id": technician.id,
        "instrument_type": "caliper",
        "level": 3,
        "assessed_on": "2026-01-10",
        "expires_on": "2027-01-10",
    }
    record_competency(store, **fields)  # type: ignore[arg-type]
    with pytest.raises(ConflictError, match="already assessed"):
        record_competency(store, **fields)  # type: ignore[arg-type]
    listed = list_competencies(store, technician_id=technician.id, instrument_type="caliper")
    assert len(listed) == 1
