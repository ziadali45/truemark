"""Audit-trail activity analytics."""

from helpers import ACTOR, make_completed_job
from truemark.activity import action_counts, actor_activity, busiest_days, entity_timeline
from truemark.specs import Customer
from truemark.store import Store


def test_actor_and_action_summaries(store: Store, customer: Customer) -> None:
    make_completed_job(store)
    actors = actor_activity(store)
    assert actors[0].actor == ACTOR
    assert actors[0].actions >= 3
    assert actors[0].entity_types >= 2
    actions = {row.action: row for row in action_counts(store)}
    assert "customer.create" in actions
    assert actions["customer.create"].actors == 1
    timeline = entity_timeline(store, entity_type="customer", entity_id=customer.id)
    assert [event.action for event in timeline] == ["customer.create"]
    days = busiest_days(store, limit=5)
    assert days[0]["actions"] == actors[0].actions
