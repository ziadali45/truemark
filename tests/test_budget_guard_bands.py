"""Guard widths implied by a procedure uncertainty budget."""

from decimal import Decimal
from pathlib import Path

import pytest

from helpers import ACTOR, cli_exit, cli_json, create_procedure_cli, quiet, run_cli
from truemark.budget_guard_bands import budget_guard_bands
from truemark.budgets import add_component
from truemark.errors import BlockedError, NotFoundError, ValidationError
from truemark.guard_bands import alpha_level
from truemark.procedures import create_procedure
from truemark.store import Store
from truemark.uncertainty import ComponentKind, Distribution


def _procedure_with_budget(store: Store) -> int:
    procedure = create_procedure(
        store,
        actor=ACTOR,
        code="PROC-GB",
        name="Guard band procedure",
        instrument_type="caliper",
        required_competency=3,
    )
    for name, estimate in (("repeatability", "0.03"), ("reference", "0.04")):
        add_component(
            store,
            actor=ACTOR,
            procedure_id=procedure.id,
            name=name,
            kind=ComponentKind.TYPE_A,
            distribution=Distribution.NORMAL,
            estimate=estimate,
        )
    return procedure.id


def test_budget_guard_widths_per_alpha(store: Store) -> None:
    rows = budget_guard_bands(store, _procedure_with_budget(store))
    assert len(rows) == 5
    # u_c = 0.05 exactly (3-4-5), U = 0.10 at k=2.
    assert {row.combined_uncertainty for row in rows} == {Decimal("0.05")}
    assert {row.expanded_uncertainty for row in rows} == {Decimal("0.10")}
    widths = [row.guard_width for row in rows]
    assert widths == sorted(widths)
    at_25 = rows[2]
    assert at_25.alpha == Decimal("0.025")
    assert at_25.guard_width == Decimal("1.9600") * Decimal("0.05")
    assert at_25.width_pct_of_expanded == Decimal("98.00")
    assert rows[0].label == "10% false-accept risk"


def test_budget_guard_bands_single_alpha_and_factor(store: Store) -> None:
    procedure_id = _procedure_with_budget(store)
    rows = budget_guard_bands(
        store,
        procedure_id,
        alphas=(alpha_level(Decimal("0.05")),),
        coverage_factor=Decimal("1"),
    )
    assert len(rows) == 1
    # Width comes from u_c, so k moves only the quoted U and its %.
    assert rows[0].guard_width == Decimal("1.6449") * Decimal("0.05")
    assert rows[0].expanded_uncertainty == Decimal("0.05")
    assert rows[0].width_pct_of_expanded == Decimal("164.49")


def test_budget_guard_band_refusals(store: Store) -> None:
    procedure = create_procedure(
        store,
        actor=ACTOR,
        code="PROC-EMPTY",
        name="No budget yet",
        instrument_type="caliper",
        required_competency=3,
    )
    with pytest.raises(BlockedError, match="no uncertainty components"):
        budget_guard_bands(store, procedure.id)
    with pytest.raises(NotFoundError):
        budget_guard_bands(store, 999)
    with pytest.raises(ValidationError):
        budget_guard_bands(store, procedure.id, alphas=())


def test_procedure_guard_bands_cli(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run_cli(db, "init")
    quiet(capsys, create_procedure_cli(db))
    add = ("procedure", "add-component", "--actor", "alice", "--procedure", "1")
    for name, estimate in (("repeatability", "0.03"), ("reference", "0.04")):
        argv = (*add, "--name", name, "--kind", "type_a", "--distribution", "normal")
        assert cli_exit(db, capsys, *argv, "--estimate", estimate) == 0
    rows = cli_json(db, capsys, "procedure", "guard-bands", "--procedure", "1")
    assert len(rows) == 5
    assert rows[2]["guard_width"] == "0.098"
    one = cli_json(db, capsys, "procedure", "guard-bands", "--procedure", "1", "--alpha", "1%")
    assert len(one) == 1 and one[0]["alpha"] == "0.01"
    bad = ("procedure", "guard-bands", "--procedure", "1", "--alpha", "3%")
    assert cli_exit(db, capsys, *bad) == 2
    assert cli_exit(db, capsys, "procedure", "guard-bands", "--procedure", "99") == 2
