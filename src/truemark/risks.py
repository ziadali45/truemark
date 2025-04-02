"""Risk register for laboratory management review.

Risks are scored likelihood times impact on 1-5 scales, owned
by a named person, and reviewed on a date. The register feeds
management review: highest scores first, overdue reviews
explicit, closed risks kept as history.
"""

from datetime import date
from typing import NamedTuple

from truemark import records
from truemark.dates import optional_date, parse_date
from truemark.errors import ValidationError
from truemark.store import Store
from truemark.validation import require_code, require_positive_int, require_text

CATEGORIES = ("technical", "commercial", "compliance", "operational", "safety")
STATUSES = ("open", "mitigated", "closed")


class Risk(NamedTuple):
    id: int
    code: str
    title: str
    category: str
    likelihood: int
    impact: int
    owner: str
    mitigation: str
    review_on: date | None
    status: str

    @property
    def score(self) -> int:
        return self.likelihood * self.impact

    @property
    def band(self) -> str:
        if self.score >= 15:
            return "high"
        if self.score >= 8:
            return "medium"
        return "low"


_COLUMNS = "id, code, title, category, likelihood, impact, owner, mitigation, review_on, status"


def create_risk(
    store: Store,
    *,
    actor: str,
    code: str,
    title: str,
    category: str,
    likelihood: int,
    impact: int,
    owner: str,
    mitigation: str = "",
    review_on: str | None = None,
) -> Risk:
    if category not in CATEGORIES:
        raise ValidationError(f"category must be one of: {', '.join(CATEGORIES)}")
    cleaned = require_code("code", code)
    review = optional_date("review_on", review_on)
    with store.mutation(actor) as actor:
        records.ensure_unique_code(store, "risks", cleaned, "risk")
        risk_id = records.insert_fields(
            store,
            "risks",
            {
                "code": cleaned,
                "title": require_text("title", title, max_length=300),
                "category": category,
                "likelihood": require_positive_int("likelihood", likelihood, maximum=5),
                "impact": require_positive_int("impact", impact, maximum=5),
                "owner": require_text("owner", owner, max_length=100),
                "mitigation": mitigation.strip(),
                "review_on": review.isoformat() if review else None,
            },
        )
        records.audit_created(
            store, actor=actor, entity_type="risk", entity_id=risk_id, code=cleaned
        )
    return get_risk(store, risk_id)


def get_risk(store: Store, risk_id: int) -> Risk:
    return records.get_record(store, Risk, "risks", _COLUMNS, risk_id, "risk")


def list_risks(
    store: Store, *, status: str | None = None, category: str | None = None
) -> list[Risk]:
    records.validate_status("risk", status, STATUSES)
    if category is not None and category not in CATEGORIES:
        raise ValidationError(f"category must be one of: {', '.join(CATEGORIES)}")
    risks = records.list_filtered(
        store,
        Risk,
        "risks",
        _COLUMNS,
        [("status", status), ("category", category)],
        "code",
    )
    return sorted(risks, key=lambda risk: (-risk.score, risk.code))


def set_risk_status(
    store: Store, *, actor: str, risk_id: int, status: str, review_on: str | None = None
) -> Risk:
    records.validate_status("risk", status, STATUSES)
    review = optional_date("review_on", review_on)
    with store.mutation(actor) as actor:
        risk = get_risk(store, risk_id)
        fields: dict[str, object] = {"status": status}
        if review is not None:
            fields["review_on"] = review.isoformat()
        records.update_fields(store, "risks", risk_id, fields)
        records.audit_change(store, actor, f"risk.{status}", "risk", risk_id, risk.code)
    return get_risk(store, risk_id)


def overdue_reviews(store: Store, *, as_of: str) -> list[Risk]:
    day = parse_date("as_of", as_of)
    rows = records.list_records(
        store,
        Risk,
        f"SELECT {_COLUMNS} FROM risks WHERE status != 'closed'"
        " AND review_on IS NOT NULL AND review_on < ? ORDER BY review_on, code",
        (day.isoformat(),),
    )
    return rows


def risk_summary(store: Store) -> dict[str, int]:
    risks = list_risks(store)
    summary = {
        "total": len(risks),
        "open": 0,
        "mitigated": 0,
        "closed": 0,
        "high": 0,
        "medium": 0,
        "low": 0,
    }
    for risk in risks:
        summary[risk.status] += 1
        if risk.status != "closed":
            summary[risk.band] += 1
    return summary
