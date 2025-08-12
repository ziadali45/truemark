"""OOT nonconformance linking and summary buckets."""

import pytest

from helpers import ACTOR, make_job, make_nonconformance
from test_oot_workflow import opened_case
from truemark.errors import ConflictError, ValidationError
from truemark.nonconformances import get_nonconformance
from truemark.oot_closure import link_nonconformance, raise_nonconformance
from truemark.oot_report import case_summary
from truemark.oot_workflow import decide_case
from truemark.specs import Severity
from truemark.store import Store


def test_raise_nonconformance_from_case(store: Store) -> None:
    case_id = opened_case(store, code="OOT-NC")
    linked = raise_nonconformance(store, actor=ACTOR, case_id=case_id, code="NC-OOT-1")
    assert linked.nonconformance_id is not None
    nc = get_nonconformance(store, linked.nonconformance_id)
    assert nc.severity is Severity.MAJOR  # ratio 1.8 maps major to major
    assert "impact case OOT-NC" in nc.description
    with pytest.raises(ConflictError, match="already linked"):
        raise_nonconformance(store, actor=ACTOR, case_id=case_id, code="NC-OOT-2")


def test_link_existing_nonconformance(store: Store) -> None:
    case_id = opened_case(store, code="OOT-LINK")
    foreign = make_nonconformance(
        store, make_job(store, code="JOB-FOREIGN").id, code="NC-FOREIGN", severity=Severity.MAJOR
    )
    with pytest.raises(ValidationError, match="not the case job"):
        link_nonconformance(store, actor=ACTOR, case_id=case_id, nonconformance_id=foreign.id)
    own = make_nonconformance(store, 1, code="NC-OWN", opened_on="2026-12-05")
    linked = link_nonconformance(store, actor=ACTOR, case_id=case_id, nonconformance_id=own.id)
    assert linked.nonconformance_id == own.id


def test_summary_buckets(store: Store) -> None:
    opened_case(store, code="OOT-S1")
    second = opened_case(store, code="OOT-S2")
    decide_case(
        store,
        actor="bob",
        case_id=second,
        decision="notify_customer",
        decided_on="2026-12-07",
        note="tell them",
    )
    rows = {
        (row.dimension, row.bucket): row.cases for row in case_summary(store, as_of="2027-01-20")
    }
    assert rows[("severity", "major")] == 2
    assert rows[("severity", "critical")] == 0
    assert rows[("decision", "pending")] == 1
    assert rows[("decision", "notify_customer")] == 1
    assert rows[("ageing", "31-90")] == 2
    assert rows[("ageing", "0-7")] == 0
