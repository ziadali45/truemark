"""Owner workload and stale-work reporting for improvements."""

import pytest

from test_budget_improvements import _budgeted_procedure, _open, _progress
from truemark.budget_improvement_report import owner_workload, stale_improvements
from truemark.budget_improvements import BudgetImprovement
from truemark.errors import ValidationError
from truemark.store import Store


def _open_resolution(store: Store, procedure_id: int, due_on: str) -> BudgetImprovement:
    return _open(
        store,
        procedure_id,
        code="IMP-RES",
        component_name="resolution",
        owner="lee",
        target_estimate="0.02",
        due_on=due_on,
    )


def test_owner_workload_groups_open_work(store: Store) -> None:
    procedure_id = _budgeted_procedure(store)
    _open(store, procedure_id)
    _open_resolution(store, procedure_id, "2027-01-31")
    workload = owner_workload(store, as_of="2027-02-15")
    assert [row.owner for row in workload] == ["lee", "sam"]
    assert workload[0].open_count == 1 and workload[0].overdue_count == 1
    assert workload[1].overdue_count == 0
    assert workload[1].largest_share_pct > workload[0].largest_share_pct
    assert owner_workload(store, as_of="2026-12-01")[0].overdue_count == 0


def test_stale_improvements_use_latest_update(store: Store) -> None:
    procedure_id = _budgeted_procedure(store)
    quiet = _open(store, procedure_id)
    active = _open_resolution(store, procedure_id, "2027-03-31")
    _progress(store, active.id, "2027-02-10", "fixture fitted")
    stale = stale_improvements(store, as_of="2027-02-15")
    assert [row.code for row in stale] == ["IMP-REP"]
    assert stale[0].id == quiet.id
    assert stale[0].last_update_on is None
    assert stale[0].days_since_update == 57
    later = stale_improvements(store, as_of="2027-04-01", stale_days=30)
    assert [row.code for row in later] == ["IMP-REP", "IMP-RES"]
    assert later[1].last_update_on is not None
    with pytest.raises(ValidationError, match="stale_days"):
        stale_improvements(store, as_of="2027-04-01", stale_days=0)
