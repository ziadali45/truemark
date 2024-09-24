from decimal import Decimal

import pytest

from helpers import ACTOR, make_job, make_store
from truemark.errors import ConflictError, InvalidTransitionError, ValidationError
from truemark.jobs import transition_job
from truemark.measurements import add_point, list_points, record_reading
from truemark.specs import JobStatus


def test_add_point_stores_exact_decimals() -> None:
    store = make_store()
    job = make_job(store)
    point = add_point(
        store,
        actor=ACTOR,
        job_id=job.id,
        label="10mm",
        nominal="10.000",
        unit="mm",
        tolerance_plus="0.5",
        tolerance_minus="0.5",
        uncertainty="0.10",
    )
    assert point.nominal == Decimal("10")
    assert point.uncertainty == Decimal("0.1")
    assert point.as_found is None
    assert list_points(store, job.id) == [point]


def test_duplicate_label_and_bad_tolerance() -> None:
    store = make_store()
    job = make_job(store)
    add_point(
        store,
        actor=ACTOR,
        job_id=job.id,
        label="P1",
        nominal="10",
        unit="mm",
        tolerance_plus="0.5",
        tolerance_minus="0.5",
        uncertainty="0.1",
    )
    with pytest.raises(ConflictError):
        add_point(
            store,
            actor=ACTOR,
            job_id=job.id,
            label="P1",
            nominal="20",
            unit="mm",
            tolerance_plus="0.5",
            tolerance_minus="0.5",
            uncertainty="0.1",
        )
    with pytest.raises(ValidationError, match="tolerance_plus must be positive"):
        add_point(
            store,
            actor=ACTOR,
            job_id=job.id,
            label="P2",
            nominal="20",
            unit="mm",
            tolerance_plus="0",
            tolerance_minus="0.5",
            uncertainty="0.1",
        )
    with pytest.raises(ValidationError, match="uncertainty"):
        add_point(
            store,
            actor=ACTOR,
            job_id=job.id,
            label="P3",
            nominal="20",
            unit="mm",
            tolerance_plus="0.5",
            tolerance_minus="0.5",
            uncertainty="-0.1",
        )


def test_record_readings_requires_as_found_first() -> None:
    store = make_store()
    job = make_job(store)
    point = add_point(
        store,
        actor=ACTOR,
        job_id=job.id,
        label="P1",
        nominal="10",
        unit="mm",
        tolerance_plus="0.5",
        tolerance_minus="0.5",
        uncertainty="0.1",
    )
    with pytest.raises(ValidationError, match="as_found"):
        record_reading(store, actor=ACTOR, point_id=point.id, phase="as_left", value="10.1")
    point = record_reading(store, actor=ACTOR, point_id=point.id, phase="as_found", value="10.9")
    assert point.as_found == Decimal("10.9")
    point = record_reading(store, actor=ACTOR, point_id=point.id, phase="as_left", value="10.1")
    assert point.as_left == Decimal("10.1")
    with pytest.raises(ValidationError, match="phase"):
        record_reading(store, actor=ACTOR, point_id=point.id, phase="during", value="10")


def test_readings_frozen_on_cancelled_job() -> None:
    store = make_store()
    job = make_job(store)
    point = add_point(
        store,
        actor=ACTOR,
        job_id=job.id,
        label="P1",
        nominal="10",
        unit="mm",
        tolerance_plus="0.5",
        tolerance_minus="0.5",
        uncertainty="0.1",
    )
    transition_job(store, actor=ACTOR, job_id=job.id, target=JobStatus.CANCELLED)
    with pytest.raises(InvalidTransitionError, match="frozen"):
        record_reading(store, actor=ACTOR, point_id=point.id, phase="as_found", value="10")
