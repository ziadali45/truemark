"""Consumables analytics: waste, dead stock, drift, attribution."""

import pytest

from helpers import ACTOR, make_job
from truemark import consumables as items
from truemark import consumables_stock as stock
from truemark.consumables_analytics import (
    dead_stock,
    job_consumption,
    movement_mix,
    price_drift,
    waste_profile,
)
from truemark.errors import ValidationError
from truemark.store import Store


def make_item(store: Store, code: str) -> int:
    return items.create_item(
        store, actor=ACTOR, code=code, name=code.title(), unit="pack", reorder_level=2
    ).id


def move(
    store: Store,
    item_id: int,
    kind: str,
    quantity: int,
    *,
    on: str = "2026-06-01",
    cost: int | None = None,
    job_id: int | None = None,
) -> None:
    stock.record_movement(
        store,
        actor=ACTOR,
        item_id=item_id,
        kind=kind,
        quantity=quantity,
        occurred_on=on,
        reason="count" if kind in ("adjust", "expire") else "",
        unit_cost_cents=cost,
        job_id=job_id,
    )


def test_movement_mix_and_waste_profile(store: Store) -> None:
    wipes = make_item(store, "WIPE")
    move(store, wipes, "receive", 100, cost=100)
    move(store, wipes, "issue", 40)
    move(store, wipes, "expire", 30)
    move(store, wipes, "adjust", -5)
    mix = {row.kind: row for row in movement_mix(store)}
    assert mix["receive"].units == 100
    assert mix["expire"].verdict == "stock is dying on the shelf"
    waste = waste_profile(store)
    assert waste[0].code == "WIPE"
    assert waste[0].waste_pct == 35.0
    assert waste[0].verdict == "a quarter of receipts wasted"


def test_dead_stock_ranks_never_issued_first(store: Store) -> None:
    stale = make_item(store, "STALE")
    move(store, stale, "receive", 10, on="2026-01-01")
    used = make_item(store, "USED")
    move(store, used, "receive", 10, on="2026-01-01")
    move(store, used, "issue", 3, on="2026-12-01")
    rows = dead_stock(store, as_of="2026-12-20")
    assert [row.code for row in rows] == ["STALE"]
    assert rows[0].verdict == "never issued"
    assert rows[0].balance == 10
    with pytest.raises(ValidationError):
        dead_stock(store, as_of="2026-12-20", quiet_days=10)


def test_price_drift_and_job_consumption(store: Store) -> None:
    job = make_job(store)
    gloves = make_item(store, "GLOVE")
    move(store, gloves, "receive", 50, on="2026-01-01", cost=100)
    move(store, gloves, "receive", 50, on="2026-11-01", cost=140)
    move(store, gloves, "issue", 10, job_id=job.id)
    move(store, gloves, "issue", 30)
    drift = price_drift(store)
    assert drift[0].change_pct == 40.0
    assert drift[0].verdict == "renegotiate or substitute"
    usage = job_consumption(store)
    assert usage[0].units_to_jobs == 10
    assert usage[0].jobs_served == 1
    assert usage[0].attributed_pct == 25.0
    assert usage[0].verdict == "mostly uncharged to jobs"


def test_waste_drift_attribution_branches(store: Store) -> None:
    job = make_job(store)
    tape = make_item(store, "TAPE")
    move(store, tape, "receive", 100, on="2026-01-01", cost=200)
    move(store, tape, "receive", 10, on="2026-06-01", cost=150)
    move(store, tape, "expire", 5, on="2026-07-01")
    move(store, tape, "issue", 20, on="2026-07-02", job_id=job.id)
    move(store, tape, "issue", 5, on="2026-07-03")
    waste = {row.code: row for row in waste_profile(store)}
    assert waste["TAPE"].verdict == "expiry is the leak"
    drift = {row.code: row for row in price_drift(store)}
    assert drift["TAPE"].verdict == "cheaper than first bought"
    usage = {row.code: row for row in job_consumption(store)}
    assert usage["TAPE"].verdict == "some leakage"
    dead = dead_stock(store, as_of="2027-06-01")
    assert dead[0].code == "TAPE"
    assert dead[0].verdict == "shelf warmer"
    mix = {row.kind: row for row in movement_mix(store)}
    assert mix["adjust"].verdict == "never recorded"


def test_corrections_rival_usage(store: Store) -> None:
    glue = make_item(store, "GLUE")
    move(store, glue, "receive", 50, on="2026-01-01", cost=100)
    move(store, glue, "issue", 10, on="2026-02-01")
    move(store, glue, "adjust", 5, on="2026-02-02")
    mix = {row.kind: row for row in movement_mix(store)}
    assert mix["adjust"].verdict == "corrections rival usage"
    waste = {row.code: row for row in waste_profile(store)}
    assert waste["GLUE"].verdict == "no waste recorded"
    drift = {row.code: row for row in price_drift(store)}
    assert drift["GLUE"].verdict == "single receipt, no trend"


def test_price_climb_and_full_attribution(store: Store) -> None:
    job = make_job(store)
    film = make_item(store, "FILM")
    move(store, film, "receive", 100, on="2026-01-01", cost=100)
    move(store, film, "receive", 100, on="2026-06-01", cost=150)
    move(store, film, "issue", 10, on="2026-06-02", job_id=job.id)
    drift = {row.code: row for row in price_drift(store)}
    assert drift["FILM"].verdict == "renegotiate or substitute"
    usage = {row.code: row for row in job_consumption(store)}
    assert usage["FILM"].verdict == "fully attributed"
    mix = {row.kind: row for row in movement_mix(store)}
    assert mix["receive"].verdict == "ordinary ledger traffic"


def test_stable_price_and_uncharged_issues(store: Store) -> None:
    job = make_job(store)
    wire = make_item(store, "WIRE")
    move(store, wire, "receive", 100, on="2026-01-01", cost=100)
    move(store, wire, "receive", 100, on="2026-06-01", cost=105)
    move(store, wire, "issue", 30, on="2026-06-02")
    move(store, wire, "issue", 5, on="2026-06-03", job_id=job.id)
    drift = {row.code: row for row in price_drift(store)}
    assert drift["WIRE"].verdict == "price broadly stable"
    usage = {row.code: row for row in job_consumption(store)}
    assert usage["WIRE"].verdict == "mostly uncharged to jobs"
