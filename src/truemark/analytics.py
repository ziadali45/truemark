"""Operational analytics: actor activity and quote conversion.

Both reports read existing records only. Actor activity summarises
the audit trail per actor over a period; quote conversion follows
quotations from issue to acceptance, decline or expiry, with the
value quoted and the value that became jobs.
"""

from typing import NamedTuple

from truemark.dates import parse_date
from truemark.errors import ValidationError
from truemark.store import Store


def _period(start: str, end: str) -> tuple[str, str]:
    first = parse_date("from", start)
    last = parse_date("to", end)
    if last < first:
        raise ValidationError("to must not be before from")
    return first.isoformat(), last.isoformat()


class ActorActivity(NamedTuple):
    actor: str
    actions: int
    entity_types: int
    first_action_on: str
    last_action_on: str
    top_action: str
    top_action_count: int


def actor_activity(store: Store, *, start: str, end: str) -> list[ActorActivity]:
    first, last = _period(start, end)
    # One query: the top action per actor comes from a correlated
    # subquery, not a second round-trip per actor.
    rows = store.query_all(
        "SELECT a.actor, COUNT(*) AS actions,"
        " COUNT(DISTINCT a.entity_type) AS types,"
        " MIN(substr(a.created_at, 1, 10)) AS first_on,"
        " MAX(substr(a.created_at, 1, 10)) AS last_on,"
        " (SELECT b.action FROM audit_entries b WHERE b.actor = a.actor"
        "   AND substr(b.created_at, 1, 10) BETWEEN ? AND ?"
        "   GROUP BY b.action ORDER BY COUNT(*) DESC, b.action LIMIT 1) AS top_action,"
        " (SELECT COUNT(*) FROM audit_entries c WHERE c.actor = a.actor"
        "   AND substr(c.created_at, 1, 10) BETWEEN ? AND ?"
        "   GROUP BY c.action ORDER BY COUNT(*) DESC LIMIT 1) AS top_count"
        " FROM audit_entries a WHERE substr(a.created_at, 1, 10) BETWEEN ? AND ?"
        " GROUP BY a.actor ORDER BY actions DESC, a.actor",
        (first, last, first, last, first, last),
    )
    return [
        ActorActivity(
            actor=str(row["actor"]),
            actions=int(row["actions"]),
            entity_types=int(row["types"]),
            first_action_on=str(row["first_on"]),
            last_action_on=str(row["last_on"]),
            top_action=str(row["top_action"] or ""),
            top_action_count=int(row["top_count"] or 0),
        )
        for row in rows
    ]


class QuoteConversion(NamedTuple):
    period: str
    quoted: int
    accepted: int
    declined: int
    expired: int
    open_quotes: int
    conversion_pct: float | None
    quoted_cents: int
    accepted_cents: int


def quote_conversion(store: Store, *, start: str, end: str) -> list[QuoteConversion]:
    """Quotation outcomes grouped by issue month."""
    first, last = _period(start, end)
    rows = store.query_all(
        "SELECT substr(q.issued_on, 1, 7) AS period, COUNT(*) AS quoted,"
        " SUM(q.status = 'accepted') AS accepted,"
        " SUM(q.status = 'declined') AS declined,"
        " SUM(q.status = 'expired') AS expired,"
        " SUM(q.status IN ('draft', 'sent')) AS open_quotes,"
        " COALESCE(SUM((SELECT SUM(l.unit_price_cents) FROM quote_lines l"
        "  WHERE l.quotation_id = q.id)), 0) AS quoted_cents,"
        " COALESCE(SUM(CASE WHEN q.status = 'accepted' THEN"
        "  (SELECT SUM(l2.unit_price_cents) FROM quote_lines l2"
        "   WHERE l2.quotation_id = q.id) ELSE 0 END), 0) AS accepted_cents"
        " FROM quotations q WHERE q.issued_on BETWEEN ? AND ?"
        " GROUP BY period ORDER BY period",
        (first, last),
    )
    result = []
    for row in rows:
        decided = int(row["accepted"]) + int(row["declined"]) + int(row["expired"])
        result.append(
            QuoteConversion(
                period=str(row["period"]),
                quoted=int(row["quoted"]),
                accepted=int(row["accepted"]),
                declined=int(row["declined"]),
                expired=int(row["expired"]),
                open_quotes=int(row["open_quotes"]),
                conversion_pct=(
                    round(int(row["accepted"]) / decided * 100, 2) if decided else None
                ),
                quoted_cents=int(row["quoted_cents"]),
                accepted_cents=int(row["accepted_cents"]),
            )
        )
    return result
