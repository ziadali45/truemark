"""Audit-trail activity analytics.

The audit trail answers who did what; this module summarises
it for management review: activity per actor, per action,
per entity type, and the full story of one entity.
"""

from typing import NamedTuple

from truemark.store import Store


class ActorActivity(NamedTuple):
    actor: str
    actions: int
    entity_types: int
    first_seen: str
    last_seen: str


class ActionCount(NamedTuple):
    action: str
    total: int
    actors: int


class EntityEvent(NamedTuple):
    id: int
    actor: str
    action: str
    detail: str
    created_at: str


def actor_activity(store: Store) -> list[ActorActivity]:
    rows = store.query_all(
        "SELECT actor, COUNT(*) AS actions,"
        " COUNT(DISTINCT entity_type) AS entity_types,"
        " MIN(created_at) AS first_seen, MAX(created_at) AS last_seen"
        " FROM audit_entries GROUP BY actor ORDER BY actions DESC, actor"
    )
    return [
        ActorActivity(
            actor=str(row["actor"]),
            actions=int(row["actions"]),
            entity_types=int(row["entity_types"]),
            first_seen=str(row["first_seen"]),
            last_seen=str(row["last_seen"]),
        )
        for row in rows
    ]


def action_counts(store: Store) -> list[ActionCount]:
    rows = store.query_all(
        "SELECT action, COUNT(*) AS total, COUNT(DISTINCT actor) AS actors"
        " FROM audit_entries GROUP BY action ORDER BY total DESC, action"
    )
    return [ActionCount(str(row["action"]), int(row["total"]), int(row["actors"])) for row in rows]


def entity_timeline(store: Store, *, entity_type: str, entity_id: int) -> list[EntityEvent]:
    rows = store.query_all(
        "SELECT id, actor, action, detail, created_at FROM audit_entries"
        " WHERE entity_type = ? AND entity_id = ? ORDER BY id",
        (entity_type, entity_id),
    )
    return [
        EntityEvent(
            id=int(row["id"]),
            actor=str(row["actor"]),
            action=str(row["action"]),
            detail=str(row["detail"]),
            created_at=str(row["created_at"]),
        )
        for row in rows
    ]


def busiest_days(store: Store, *, limit: int = 10) -> list[dict[str, object]]:
    rows = store.query_all(
        "SELECT substr(created_at, 1, 10) AS day, COUNT(*) AS actions,"
        " COUNT(DISTINCT actor) AS actors FROM audit_entries"
        " GROUP BY day ORDER BY actions DESC, day LIMIT ?",
        (max(1, min(limit, 100)),),
    )
    return [
        {"day": str(row["day"]), "actions": int(row["actions"]), "actors": int(row["actors"])}
        for row in rows
    ]
