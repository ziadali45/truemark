"""Forward workload forecast."""

from helpers import make_instrument
from truemark.specs import Customer
from truemark.store import Store
from truemark.workload import workload_forecast


def test_forecast_buckets_due_instruments(store: Store, customer: Customer) -> None:
    make_instrument(store, customer.id)
    forecast = workload_forecast(store, as_of="2027-01-15", weeks=4)
    assert len(forecast) == 4
    assert sum(week.instruments_due for week in forecast) == 1
    due_week = next(week for week in forecast if week.instruments_due == 1)
    assert due_week.customers == 1
    later = workload_forecast(store, as_of="2027-03-01", weeks=2)
    assert later[0].overdue_carried == 1
    assert later[0].instruments_due == 1
