"""PT trending, bias detection and performance summaries."""

from decimal import Decimal

from helpers import ACTOR
from truemark.proficiency import close_round, create_round, open_round
from truemark.proficiency_analytics import bias_reports, own_entries, parameter_trend
from truemark.proficiency_performance import parameter_performance, provider_performance
from truemark.proficiency_results import record_result
from truemark.store import Store


def _round(
    store: Store, code: str, measurand: str, provider: str, own_value: str, opened: str
) -> None:
    """One closed round, assigned 100, sigma 1, so z = own_value - 100."""
    pt_round = create_round(
        store,
        actor=ACTOR,
        code=code,
        title=code,
        measurand=measurand,
        unit="g",
        assigned_value="100",
        assigned_uncertainty="0.1",
        sigma_pt="1",
        provider=provider,
    )
    open_round(store, actor=ACTOR, round_id=pt_round.id, opened_on=opened)
    record_result(
        store,
        actor=ACTOR,
        round_id=pt_round.id,
        participant_code="OWN",
        value=own_value,
        uncertainty="0.1",
        reported_on=opened,
        is_own_lab=True,
    )
    record_result(
        store,
        actor=ACTOR,
        round_id=pt_round.id,
        participant_code="PEER",
        value="99",
        uncertainty="0.1",
        reported_on=opened,
    )
    close_round(store, actor=ACTOR, round_id=pt_round.id, closed_on=opened)


def _seed(store: Store) -> None:
    _round(store, "PT-M1", "mass", "ProvA", "101", "2026-01-10")
    _round(store, "PT-M2", "mass", "ProvA", "101.5", "2026-04-10")
    _round(store, "PT-M3", "mass", "ProvA", "102", "2026-07-10")
    _round(store, "PT-T1", "temperature", "ProvA", "99", "2026-02-10")
    _round(store, "PT-T2", "temperature", "ProvA", "100", "2026-05-10")
    _round(store, "PT-T3", "temperature", "ProvA", "101", "2026-08-10")
    _round(store, "PT-P1", "pressure", "ProvB", "103", "2026-03-10")
    _round(store, "PT-P2", "pressure", "ProvB", "100", "2026-06-10")


def test_own_entries_exclude_peers_and_order_by_opening(store: Store) -> None:
    _seed(store)
    entries = own_entries(store)
    assert [e.round_code for e in entries] == [
        "PT-M1",
        "PT-T1",
        "PT-P1",
        "PT-M2",
        "PT-T2",
        "PT-P2",
        "PT-M3",
        "PT-T3",
    ]
    assert entries[0].provider == "ProvA"


def test_parameter_trend_delta_and_rolling_mean(store: Store) -> None:
    _seed(store)
    trend = parameter_trend(store, measurand="mass")
    assert [t.z_score for t in trend] == [Decimal(1), Decimal("1.5"), Decimal(2)]
    assert [t.delta_z for t in trend] == [None, Decimal("0.5"), Decimal("0.5")]
    assert [t.rolling_mean_z for t in trend] == [Decimal(1), Decimal("1.25"), Decimal("1.5")]
    assert all(t.verdict == "satisfactory" for t in trend)
    assert trend[0].en_number > 7  # 1 / sqrt(0.1^2 + 0.1^2)
    assert len(parameter_trend(store)) == 8
    assert parameter_trend(store, measurand="length") == []


def test_bias_and_drift_flags(store: Store) -> None:
    _seed(store)
    reports = {report.measurand: report for report in bias_reports(store)}
    mass = reports["mass"]
    assert mass.rounds == 3 and mass.mean_z == Decimal("1.5")
    assert mass.mean_abs_z == Decimal("1.5") and mass.positive == 3
    assert mass.negative == 0 and mass.biased and mass.drifting
    assert mass.slope_z_per_round == Decimal("0.5")
    temperature = reports["temperature"]
    assert temperature.mean_z == 0 and not temperature.biased
    assert temperature.slope_z_per_round == 1 and temperature.drifting
    assert (temperature.positive, temperature.negative) == (1, 1)
    pressure = reports["pressure"]
    assert pressure.rounds == 2 and not pressure.biased and not pressure.drifting


def test_provider_and_parameter_performance(store: Store) -> None:
    _seed(store)
    providers = {(s.group, s.measurand): s for s in provider_performance(store)}
    prov_b = providers[("ProvB", "pressure")]
    assert prov_b.rounds == 2 and prov_b.satisfactory == 1
    assert prov_b.unsatisfactory == 1 and prov_b.questionable == 0
    assert prov_b.satisfactory_pct == Decimal(50)
    assert prov_b.mean_z == Decimal("1.5") and prov_b.worst_abs_z == 3
    assert providers[("ProvA", "mass")].satisfactory_pct == 100
    parameters = parameter_performance(store)
    assert [s.measurand for s in parameters] == ["pressure", "mass", "temperature"]
    assert parameters[1].mean_abs_en > parameters[2].mean_abs_en


def test_analytics_on_empty_history(store: Store) -> None:
    assert own_entries(store) == []
    assert parameter_trend(store) == []
    assert bias_reports(store) == []
    assert provider_performance(store) == []
    assert parameter_performance(store) == []
