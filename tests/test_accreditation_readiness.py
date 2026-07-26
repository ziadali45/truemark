"""Accreditation readiness: expiry horizon and coverage gaps."""

from decimal import Decimal

import pytest

from helpers import ACTOR
from truemark.accreditation import create_scope
from truemark.accreditation_assessments import record_assessment
from truemark.accreditation_checks import set_scope_status
from truemark.accreditation_readiness import (
    assessment_cadence,
    body_coverage,
    branch_coverage,
    cmc_profile,
    coverage_gaps,
    expiry_horizon,
    parameter_coverage,
    readiness_scorecard,
    readiness_totals,
)
from truemark.accreditation_renewal import (
    assessment_outcomes,
    assessor_history,
    certificate_register,
    renewal_plan,
    validity_timeline,
)
from truemark.accreditation_risk import claim_risk_register, parameter_depth
from truemark.branches import create_branch
from truemark.errors import ValidationError
from truemark.store import Store


def add_scope(
    store: Store,
    code: str,
    *,
    low: str = "0",
    high: str = "300",
    valid_to: str | None = "2028-12-31",
    parameter: str = "length",
    unit: str = "mm",
) -> int:
    scope = create_scope(
        store,
        actor=ACTOR,
        code=code,
        unit=unit,
        parameter=parameter,
        valid_from="2026-01-01",
        range_low=low,
        range_high=high,
        cmc_value="0.01",
        valid_to=valid_to,
    )
    return scope.id


def test_expiry_horizon_orders_soonest_first_and_buckets(store: Store) -> None:
    add_scope(store, "SCOPE-FAR", valid_to="2029-06-30")
    add_scope(store, "SCOPE-SOON", low="300", high="600", valid_to="2027-02-15")
    add_scope(store, "SCOPE-OPEN", low="600", high="900", valid_to=None)
    rows = expiry_horizon(store, as_of="2026-12-26")
    assert [row.scope_code for row in rows] == ["SCOPE-SOON", "SCOPE-FAR", "SCOPE-OPEN"]
    assert rows[0].bucket == "within-90-days"
    assert rows[0].days_left == 51
    assert rows[1].bucket == "beyond-a-year"
    assert rows[2].bucket == "open-ended"
    assert rows[2].days_left is None


def test_expiry_horizon_window_keeps_expired_and_drops_open_ended(store: Store) -> None:
    add_scope(store, "SCOPE-LAPSED", valid_to="2026-11-30")
    add_scope(store, "SCOPE-OPEN", low="300", high="600", valid_to=None)
    add_scope(store, "SCOPE-FAR", low="600", high="900", valid_to="2029-06-30")
    rows = expiry_horizon(store, as_of="2026-12-26", within_days=180)
    assert [row.scope_code for row in rows] == ["SCOPE-LAPSED"]
    assert rows[0].bucket == "expired"
    assert rows[0].days_left == -26


@pytest.mark.parametrize("within", [-1, 3651])
def test_expiry_horizon_refuses_an_absurd_window(store: Store, within: int) -> None:
    with pytest.raises(ValidationError, match="within_days"):
        expiry_horizon(store, as_of="2026-12-26", within_days=within)


def test_coverage_gaps_finds_the_hole_between_scopes(store: Store) -> None:
    add_scope(store, "SCOPE-LOW", low="0", high="300")
    add_scope(store, "SCOPE-HIGH", low="500", high="900")
    gaps = coverage_gaps(
        store, parameter="length", unit="mm", range_low="0", range_high="1000", as_of="2026-12-26"
    )
    assert [(gap.gap_low, gap.gap_high) for gap in gaps] == [
        (Decimal("300"), Decimal("500")),
        (Decimal("900"), Decimal("1000")),
    ]
    assert gaps[0].width == Decimal("200")


def test_coverage_gaps_touching_ranges_leave_no_hole(store: Store) -> None:
    add_scope(store, "SCOPE-LOW", low="0", high="300")
    add_scope(store, "SCOPE-HIGH", low="300", high="600")
    gaps = coverage_gaps(
        store, parameter="length", unit="mm", range_low="100", range_high="500", as_of="2026-12-26"
    )
    assert gaps == []


def test_coverage_gaps_ignores_other_units_and_expired_scopes(store: Store) -> None:
    add_scope(store, "SCOPE-INCH", low="0", high="12", unit="in")
    add_scope(store, "SCOPE-LAPSED", low="0", high="300", valid_to="2026-06-30")
    gaps = coverage_gaps(
        store, parameter="length", unit="mm", range_low="0", range_high="300", as_of="2026-12-26"
    )
    assert len(gaps) == 1
    assert gaps[0].width == Decimal("300")


def test_coverage_gaps_refuses_an_inverted_interval(store: Store) -> None:
    with pytest.raises(ValidationError, match="must exceed"):
        coverage_gaps(
            store,
            parameter="length",
            unit="mm",
            range_low="300",
            range_high="0",
            as_of="2026-12-26",
        )


def test_parameter_coverage_counts_standing_and_fallen_scopes(store: Store) -> None:
    add_scope(store, "SCOPE-LOW", low="0", high="300", valid_to="2027-12-31")
    fallen = add_scope(store, "SCOPE-HIGH", low="300", high="600")
    set_scope_status(store, actor=ACTOR, scope_id=fallen, status="suspended")
    add_scope(store, "SCOPE-MASS", parameter="mass", unit="kg", low="0", high="50")
    rows = parameter_coverage(store, as_of="2026-12-26")
    length = next(row for row in rows if row.parameter == "length")
    assert (length.active_scopes, length.suspended_scopes, length.withdrawn_scopes) == (1, 1, 0)
    assert length.covered_low == Decimal("0")
    assert length.covered_high == Decimal("300")
    assert str(length.nearest_expiry) == "2027-12-31"
    mass = next(row for row in rows if row.parameter == "mass")
    assert mass.covered_high == Decimal("50")


def test_cmc_profile_reads_low_middle_and_high(store: Store) -> None:
    scope_id = add_scope(store, "SCOPE-LEN", low="0", high="300")
    points = cmc_profile(store, scope_id)
    assert [point.at_value for point in points] == [Decimal("0"), Decimal("150"), Decimal("300")]
    assert {point.cmc for point in points} == {Decimal("0.01")}
    assert points[0].scope_code == "SCOPE-LEN"


def test_cmc_profile_relative_ppm_grows_with_value(store: Store) -> None:
    scope = create_scope(
        store,
        actor=ACTOR,
        code="SCOPE-PPM",
        parameter="voltage",
        range_low="0",
        range_high="1000",
        unit="V",
        cmc_value="100",
        cmc_kind="relative_ppm",
        valid_from="2026-01-01",
    )
    points = cmc_profile(store, scope.id)
    assert points[0].cmc == Decimal("0")
    assert points[1].cmc == Decimal("0.05")
    assert points[2].cmc == Decimal("0.1")


def test_scorecard_ranks_not_ready_then_at_risk_then_ready(store: Store) -> None:
    ready = create_scope(
        store,
        actor=ACTOR,
        code="SCOPE-READY",
        unit="mm",
        parameter="length",
        valid_from="2026-01-01",
        range_low="0",
        range_high="300",
        cmc_value="0.01",
        valid_to="2029-12-31",
        accrediting_body="National Accreditation Body",
        certificate_ref="CERT-1",
    )
    record_assessment(
        store,
        actor=ACTOR,
        scope_id=ready.id,
        assessed_on="2026-06-01",
        assessor="external assessor",
        outcome="confirmed",
        next_assessment_on="2027-06-01",
    )
    add_scope(store, "SCOPE-NEW", low="300", high="600")
    lapsed = add_scope(store, "SCOPE-LAPSED", low="600", high="900", valid_to="2026-06-30")
    record_assessment(
        store,
        actor=ACTOR,
        scope_id=lapsed,
        assessed_on="2025-06-01",
        assessor="external assessor",
        outcome="confirmed",
        next_assessment_on="2026-06-01",
    )
    card = readiness_scorecard(store, as_of="2026-12-26")
    assert [(row.scope_code, row.verdict) for row in card] == [
        ("SCOPE-LAPSED", "not-ready"),
        ("SCOPE-NEW", "at-risk"),
        ("SCOPE-READY", "ready"),
    ]
    assert "never assessed" in card[1].reasons
    assert card[0].assessment_overdue_days == 208
    totals = readiness_totals(store, as_of="2026-12-26")
    assert (totals.ready, totals.at_risk, totals.not_ready) == (1, 1, 1)
    assert totals.assessments_overdue == 1


def test_branch_coverage_names_unscoped_claims_last(store: Store) -> None:
    branch = create_branch(store, actor=ACTOR, code="NORTH", name="North Lab")
    create_scope(
        store,
        actor=ACTOR,
        code="SCOPE-NORTH",
        branch_id=branch.id,
        cmc_value="0.01",
        range_high="300",
        range_low="0",
        valid_from="2026-01-01",
        parameter="length",
        unit="mm",
        accrediting_body="National Accreditation Body",
        certificate_ref="CERT-N",
    )
    add_scope(store, "SCOPE-FREE", low="300", high="600")
    rows = branch_coverage(store, as_of="2026-12-26")
    assert [row.branch_code for row in rows] == ["NORTH", "UNSCOPED"]
    assert rows[0].active_scopes == 1
    assert rows[0].parameters == "length"
    bodies = body_coverage(store, as_of="2026-12-26")
    by_body = {row.accrediting_body: row for row in bodies}
    assert by_body["National Accreditation Body"].certificate_refs == 1
    assert by_body["(none recorded)"].scopes == 1


def test_assessment_cadence_states(store: Store) -> None:
    scope_id = add_scope(store, "SCOPE-CAD")
    add_scope(store, "SCOPE-NONE", low="300", high="600")
    record_assessment(
        store,
        scope_id=scope_id,
        assessed_on="2026-01-10",
        assessor="UKAS",
        outcome="confirmed",
        next_assessment_on="2027-01-10",
        actor="alice",
        note="",
    )
    rows = {row.scope_code: row for row in assessment_cadence(store, as_of="2026-12-26")}
    assert rows["SCOPE-CAD"].state == "due within 90 days"
    assert rows["SCOPE-CAD"].assessments == 1
    assert rows["SCOPE-NONE"].state == "never assessed"


def test_renewal_plan_counts_back_from_validity(store: Store) -> None:
    add_scope(store, "SCOPE-REN", valid_to="2027-06-30")
    tasks = renewal_plan(store, as_of="2026-12-26")
    assert len(tasks) == 5
    assert tasks[0].task == "evidence pack assembled"
    assert tasks[-1].task == "findings closed"
    assert all(not task.overdue for task in tasks)


def test_assessment_outcomes_share(store: Store) -> None:
    scope_id = add_scope(store, "SCOPE-OUT")
    record_assessment(
        store,
        scope_id=scope_id,
        assessed_on="2026-06-01",
        assessor="Body",
        outcome="confirmed",
        next_assessment_on="2027-06-01",
        actor=ACTOR,
        note="",
    )
    rows = assessment_outcomes(store)
    assert rows[0].outcome == "confirmed"
    assert rows[0].share_pct == 100.0


def test_certificate_register_names_unreferenced(store: Store) -> None:
    add_scope(store, "SCOPE-CERT")
    rows = certificate_register(store, as_of="2026-12-26")
    assert rows[0].certificate_ref == "(no certificate ref)"
    assert rows[0].verdict == "unreferenced claims"


def test_assessor_history_flags_adverse_and_overdue(store: Store) -> None:
    first = add_scope(store, "SCOPE-A1")
    second = add_scope(store, "SCOPE-A2", low="300", high="600")
    record_assessment(
        store,
        actor=ACTOR,
        scope_id=first,
        assessed_on="2025-03-01",
        assessor="Strict Body",
        outcome="reduced",
        next_assessment_on="2026-03-01",
    )
    record_assessment(
        store,
        actor=ACTOR,
        scope_id=second,
        assessed_on="2025-04-01",
        assessor="Strict Body",
        outcome="suspended",
        next_assessment_on="2027-04-01",
    )
    record_assessment(
        store,
        actor=ACTOR,
        scope_id=first,
        assessed_on="2026-03-05",
        assessor="Kind Body",
        outcome="confirmed",
        next_assessment_on="2027-03-05",
    )
    rows = assessor_history(store, as_of="2026-12-26")
    assert [row.assessor for row in rows] == ["Strict Body", "Kind Body"]
    assert rows[0].adverse == 2
    assert rows[0].scopes_seen == 2
    assert rows[0].verdict == "adverse pattern"
    # The overdue follow-up belonged to a superseded visit.
    assert rows[0].overdue_followups == 0
    assert rows[1].verdict == "clean history"
    assert str(rows[1].latest_on) == "2026-03-05"


def test_validity_timeline_buckets_expiries_by_quarter(store: Store) -> None:
    add_scope(store, "SCOPE-LAPSED", valid_to="2026-11-30")
    add_scope(store, "SCOPE-Q1", low="300", high="600", valid_to="2027-02-15")
    add_scope(store, "SCOPE-FAR", low="600", high="900", valid_to="2028-12-31")
    rows = validity_timeline(store, as_of="2026-12-26", quarters=4)
    assert [row.quarter for row in rows] == ["2026-Q4", "2027-Q1", "2027-Q2", "2027-Q3"]
    assert rows[0].scopes_expiring == 1
    assert rows[0].verdict == "carries expired scopes"
    assert rows[1].scopes_expiring == 1
    assert rows[1].cumulative_scopes == 2
    assert rows[1].cumulative_pct == 66.7
    assert rows[2].verdict == "quiet quarter"
    with pytest.raises(ValidationError, match="quarters"):
        validity_timeline(store, as_of="2026-12-26", quarters=0)


def test_parameter_depth_names_single_point_of_failure(store: Store) -> None:
    add_scope(store, "SCOPE-LEN-A", low="0", high="300")
    add_scope(store, "SCOPE-LEN-B", low="300", high="1000")
    add_scope(store, "SCOPE-MASS", parameter="mass", unit="kg", low="0", high="50")
    add_scope(store, "SCOPE-LAPSED", low="1000", high="1200", valid_to="2026-06-30")
    rows = parameter_depth(store, as_of="2026-12-26")
    assert [row.parameter for row in rows] == ["mass", "length"]
    assert rows[0].verdict == "single point of failure"
    assert rows[1].active_scopes == 2
    assert rows[1].covered_width == Decimal("1000")
    assert rows[1].widest_scope == "SCOPE-LEN-B"
    assert rows[1].best_cmc == Decimal("0.01")


def test_claim_risk_register_ranks_worst_claim_first(store: Store) -> None:
    fallen = add_scope(store, "SCOPE-FALLEN", valid_to="2026-06-30")
    set_scope_status(store, actor=ACTOR, scope_id=fallen, status="suspended")
    add_scope(store, "SCOPE-PLAIN", low="300", high="600")
    rows = claim_risk_register(store, as_of="2026-12-26")
    assert rows[0].scope_code == "SCOPE-FALLEN"
    assert rows[0].risk_score >= 90
    assert "suspended" in rows[0].drivers
    assert "expired" in rows[0].drivers
    assert rows[0].verdict == "act before claiming"
    assert rows[1].risk_score < rows[0].risk_score
    with pytest.raises(ValidationError, match="limit"):
        claim_risk_register(store, as_of="2026-12-26", limit=0)


def test_cadence_and_certificate_state_branches(store: Store) -> None:
    overdue = add_scope(store, "SCOPE-OVERDUE")
    no_next = add_scope(store, "SCOPE-NO-NEXT", low="300", high="600")
    scheduled = add_scope(store, "SCOPE-SCHEDULED", low="600", high="900")
    for scope_id, assessed, nxt in (
        (overdue, "2025-01-10", "2026-01-10"),
        (no_next, "2026-01-10", None),
        (scheduled, "2026-01-10", "2028-01-10"),
    ):
        record_assessment(
            store,
            actor=ACTOR,
            scope_id=scope_id,
            assessed_on=assessed,
            assessor="Body",
            outcome="confirmed",
            next_assessment_on=nxt,
        )
    cadence = {row.scope_code: row for row in assessment_cadence(store, as_of="2026-12-26")}
    assert cadence["SCOPE-OVERDUE"].state == "overdue"
    assert cadence["SCOPE-NO-NEXT"].state == "no next date recorded"
    assert cadence["SCOPE-SCHEDULED"].state == "scheduled"
    with pytest.raises(ValidationError, match="within_days"):
        renewal_plan(store, as_of="2026-12-26", within_days=10)
    register = certificate_register(store, as_of="2026-12-26")
    assert register[0].verdict == "unreferenced claims"


def test_certificate_verdict_branches(store: Store) -> None:
    def scoped(code: str, low: str, high: str, ref: str, valid_to: str) -> int:
        return create_scope(
            store,
            actor=ACTOR,
            code=code,
            parameter="length",
            unit="mm",
            range_low=low,
            range_high=high,
            cmc_value="0.01",
            valid_from="2026-01-01",
            valid_to=valid_to,
            accrediting_body="Body",
            certificate_ref=ref,
        ).id

    scoped("SCOPE-EXP-CERT", "0", "100", "CERT-OLD", "2026-06-30")
    scoped("SCOPE-SOON-CERT", "100", "200", "CERT-SOON", "2027-03-31")
    held = scoped("SCOPE-HELD-CERT", "200", "300", "CERT-HELD", "2029-12-31")
    set_scope_status(store, actor=ACTOR, scope_id=held, status="suspended")
    scoped("SCOPE-CLEAN-CERT", "300", "400", "CERT-CLEAN", "2029-12-31")
    rows = {row.certificate_ref: row for row in certificate_register(store, as_of="2026-12-26")}
    assert rows["CERT-OLD"].verdict == "certificate expired"
    assert rows["CERT-SOON"].verdict == "renewal window open"
    assert rows["CERT-HELD"].verdict == "carries suspended scopes"
    assert rows["CERT-CLEAN"].verdict == "standing"


def test_timeline_cluster_depth_and_risk_branches(store: Store) -> None:
    for index in range(4):
        add_scope(
            store,
            f"SCOPE-CLUSTER-{index}",
            low=str(index * 100),
            high=str(index * 100 + 100),
            valid_to="2027-05-31",
        )
    add_scope(store, "SCOPE-DEEP", low="400", high="500", valid_to="2029-12-31")
    timeline = validity_timeline(store, as_of="2026-12-26", quarters=3)
    assert any(row.verdict == "renewal cluster" for row in timeline)
    depth = parameter_depth(store, as_of="2026-12-26")
    assert depth[0].verdict == "layered coverage"
    risks = claim_risk_register(store, as_of="2026-12-26")
    assert any(row.verdict in {"watch closely", "minor exposure"} for row in risks)
    empty = validity_timeline(store, as_of="2035-01-01", quarters=2)
    assert empty[0].cumulative_pct == 100.0


def test_clean_claim_and_assessor_followup_branches(store: Store) -> None:
    clean = create_scope(
        store,
        actor=ACTOR,
        code="SCOPE-CLEAN",
        parameter="length",
        unit="mm",
        range_low="0",
        range_high="300",
        cmc_value="0.01",
        valid_from="2026-01-01",
        valid_to="2030-12-31",
        accrediting_body="Body",
        certificate_ref="CERT-1",
    )
    record_assessment(
        store,
        actor=ACTOR,
        scope_id=clean.id,
        assessed_on="2026-06-01",
        assessor="Prompt Body",
        outcome="confirmed",
        next_assessment_on="2027-06-01",
    )
    late = add_scope(store, "SCOPE-LATE-FOLLOW", low="300", high="600")
    record_assessment(
        store,
        actor=ACTOR,
        scope_id=late,
        assessed_on="2025-06-01",
        assessor="Slow Body",
        outcome="confirmed",
        next_assessment_on="2026-06-01",
    )
    risks = {row.scope_code: row for row in claim_risk_register(store, as_of="2026-12-26")}
    assert risks["SCOPE-CLEAN"].verdict in {"clean claim", "minor exposure"}
    assert risks["SCOPE-CLEAN"].risk_score < risks["SCOPE-LATE-FOLLOW"].risk_score
    history = {row.assessor: row for row in assessor_history(store, as_of="2026-12-26")}
    assert history["Slow Body"].verdict == "follow-ups overdue"
    assert history["Prompt Body"].verdict == "clean history"
