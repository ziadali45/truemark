"""Monte Carlo cross-check: agreement, divergence flag, reporting."""

from decimal import Decimal

import pytest

from helpers import ACTOR
from truemark.budget_template_components import add_template_component
from truemark.budget_templates import create_template
from truemark.errors import ValidationError
from truemark.store import Store
from truemark.uncertainty_crosscheck import (
    cross_check_summary,
    latest_cross_checks,
    list_cross_checks,
    run_cross_check,
)


def _template(store: Store, code: str = "LEN-XC") -> int:
    template = create_template(
        store,
        actor=ACTOR,
        code=code,
        parameter="length",
        unit="mm",
        range_low="-250",
        range_high="500",
    )
    add_template_component(
        store,
        actor=ACTOR,
        template_id=template.id,
        name="repeatability",
        kind="type_a",
        distribution="normal",
        estimate="0.03",
        degrees_of_freedom=9,
    )
    add_template_component(
        store,
        actor=ACTOR,
        template_id=template.id,
        name="display resolution",
        kind="type_b",
        distribution="rectangular",
        estimate="0.01",
    )
    return template.id


def test_cross_check_agrees_within_tolerance(store: Store) -> None:
    template_id = _template(store)
    check = run_cross_check(store, actor=ACTOR, template_id=template_id, run_on="2026-12-25")
    assert check.component_count == 2
    assert check.divergent is False
    assert check.divergence_pct < Decimal("2")
    assert check.coverage_low < 0 < check.coverage_high
    again = run_cross_check(store, actor=ACTOR, template_id=template_id, run_on="2026-12-26")
    # Same seed and trials reproduce the sampled deviation exactly.
    assert again.monte_carlo_sd == check.monte_carlo_sd
    assert [row.id for row in list_cross_checks(store, template_id=template_id)] == [
        again.id,
        check.id,
    ]


def test_tight_tolerance_flags_divergence(store: Store) -> None:
    template_id = _template(store)
    check = run_cross_check(
        store,
        actor=ACTOR,
        template_id=template_id,
        run_on="2026-12-25",
        trials=1000,
        tolerance_pct="0.001",
    )
    assert check.divergent is True
    assert [row.id for row in list_cross_checks(store, divergent_only=True)] == [check.id]
    latest = latest_cross_checks(store, divergent_only=True)
    assert [(row.template_code, row.divergent) for row in latest] == [("LEN-XC", True)]
    summary = cross_check_summary(store)
    assert summary["total_runs"] == 1
    assert summary["templates_currently_divergent"] == 1


def test_cross_check_validation(store: Store) -> None:
    template_id = _template(store)
    with pytest.raises(ValidationError, match="trials"):
        run_cross_check(store, actor=ACTOR, template_id=template_id, run_on="2026-12-25", trials=10)
    with pytest.raises(ValidationError, match="tolerance_pct"):
        run_cross_check(
            store, actor=ACTOR, template_id=template_id, run_on="2026-12-25", tolerance_pct="0"
        )
    empty = create_template(
        store,
        actor=ACTOR,
        code="EMPTY-XC",
        parameter="mass",
        unit="g",
        range_low="0",
        range_high="10",
    )
    with pytest.raises(ValidationError, match="at least one component"):
        run_cross_check(store, actor=ACTOR, template_id=empty.id, run_on="2026-12-25")
