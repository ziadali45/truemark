"""KPI trending and breach reports for quality objectives.

Status is read against target and threshold in the objective's
direction: ``met`` at or beyond target, ``warning`` between
threshold and target, ``breach`` beyond threshold. The breach
report uses each active objective's latest measurement, and
lists objectives never measured as ``missing`` rather than
letting silence look like success.
"""

from datetime import date
from decimal import Decimal
from typing import NamedTuple

from truemark.objectives import QualityObjective, get_objective, list_objectives
from truemark.objectives_measure import list_measurements
from truemark.store import Store


def status_of(objective: QualityObjective, value: Decimal) -> str:
    if objective.direction == "higher":
        if value >= objective.target_value:
            return "met"
        return "warning" if value >= objective.threshold_value else "breach"
    if value <= objective.target_value:
        return "met"
    return "warning" if value <= objective.threshold_value else "breach"


class TrendRow(NamedTuple):
    code: str
    period_start: date
    period_end: date
    value: Decimal
    target_value: Decimal
    threshold_value: Decimal
    status: str
    delta: Decimal | None
    source: str


def objective_trend(store: Store, objective_id: int) -> list[TrendRow]:
    objective = get_objective(store, objective_id)
    rows: list[TrendRow] = []
    previous: Decimal | None = None
    for measurement in list_measurements(store, objective_id):
        rows.append(
            TrendRow(
                code=objective.code,
                period_start=measurement.period_start,
                period_end=measurement.period_end,
                value=measurement.value,
                target_value=objective.target_value,
                threshold_value=objective.threshold_value,
                status=status_of(objective, measurement.value),
                delta=None if previous is None else measurement.value - previous,
                source=measurement.source,
            )
        )
        previous = measurement.value
    return rows


class BreachRow(NamedTuple):
    code: str
    name: str
    owner: str
    metric_kind: str
    latest_period: date | None
    latest_value: Decimal | None
    status: str
    periods_measured: int


def _breach_row(objective: QualityObjective, store: Store) -> BreachRow | None:
    measurements = list_measurements(store, objective.id)
    identity = (objective.code, objective.name, objective.owner, objective.metric_kind)
    if not measurements:
        return BreachRow(*identity, None, None, "missing", 0)
    latest = measurements[-1]
    status = status_of(objective, latest.value)
    if status == "met":
        return None
    return BreachRow(*identity, latest.period_start, latest.value, status, len(measurements))


def objective_breaches(store: Store) -> list[BreachRow]:
    """Active objectives whose latest measurement is not met."""
    rows = [
        _breach_row(objective, store)
        for objective in list_objectives(store, active_only=True, limit=500)
    ]
    return [row for row in rows if row is not None]


class ObjectiveSummary(NamedTuple):
    code: str
    metric_kind: str
    owner: str
    periods_measured: int
    met: int
    warning: int
    breach: int
    latest_status: str


def objective_summary(store: Store) -> list[ObjectiveSummary]:
    rows: list[ObjectiveSummary] = []
    for objective in list_objectives(store, limit=500):
        statuses = [status_of(objective, m.value) for m in list_measurements(store, objective.id)]
        rows.append(
            ObjectiveSummary(
                code=objective.code,
                metric_kind=objective.metric_kind,
                owner=objective.owner,
                periods_measured=len(statuses),
                met=statuses.count("met"),
                warning=statuses.count("warning"),
                breach=statuses.count("breach"),
                latest_status=statuses[-1] if statuses else "missing",
            )
        )
    return rows
