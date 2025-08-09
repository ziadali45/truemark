"""Summary counts for OOT cases: severity, decision and ageing.

One row per bucket, zero buckets included, so the report shape is
stable week to week and a missing severity means none occurred
rather than the query forgetting it. Ageing counts open cases only,
by whole days since opening on the report day: a closed case is
history, not queue. Decisions count every case, with ``pending``
for those still awaiting a risk decision.
"""

from typing import NamedTuple

from truemark.dates import parse_date
from truemark.oot_cases import DECISIONS, SEVERITIES
from truemark.store import Store

AGEING_BUCKETS = ("0-7", "8-30", "31-90", "over-90")


class OotSummaryRow(NamedTuple):
    dimension: str
    bucket: str
    cases: int


def _ageing_bucket(days_open: int) -> str:
    if days_open <= 7:
        return "0-7"
    if days_open <= 30:
        return "8-30"
    return "31-90" if days_open <= 90 else "over-90"


def case_summary(store: Store, *, as_of: str) -> list[OotSummaryRow]:
    """Bucket counts by severity, decision and open-case ageing."""
    day = parse_date("as_of", as_of)
    rows = store.query_all(
        "SELECT severity, decision, status, opened_on FROM oot_cases ORDER BY id", ()
    )
    severity_counts = dict.fromkeys(SEVERITIES, 0)
    decision_counts = dict.fromkeys(("pending", *DECISIONS), 0)
    ageing_counts = dict.fromkeys(AGEING_BUCKETS, 0)
    for row in rows:
        severity_counts[str(row["severity"])] += 1
        decision_counts[str(row["decision"]) or "pending"] += 1
        if row["status"] == "open":
            opened = parse_date("opened_on", str(row["opened_on"]))
            ageing_counts[_ageing_bucket(max(0, (day - opened).days))] += 1
    summary: list[OotSummaryRow] = []
    for dimension, counts in (
        ("severity", severity_counts),
        ("decision", decision_counts),
        ("ageing", ageing_counts),
    ):
        summary.extend(OotSummaryRow(dimension, bucket, count) for bucket, count in counts.items())
    return summary
