"""Management review pack aggregation and rendering."""

from helpers import ACTOR, make_completed_job
from truemark.review import management_review, render_review_markdown
from truemark.risks import create_risk
from truemark.store import Store


def test_management_review_sections(store: Store) -> None:
    make_completed_job(store)
    create_risk(
        store,
        actor=ACTOR,
        code="RISK-REV",
        title="Review risk",
        category="compliance",
        likelihood=3,
        impact=4,
        owner="alice",
        review_on="2026-12-01",
    )
    review = management_review(store, as_of="2026-12-25")
    assert review["quality"]["open_major_findings"] == 0
    assert review["operations"]["sla_completed_jobs"] == 1
    assert review["risks"]["total"] == 1
    assert review["risks"]["overdue_reviews"] == 1
    assert review["recent_snapshots"] == []
    markdown = render_review_markdown(review)
    assert "# Management review pack" in markdown
    assert "## Quality" in markdown
    assert "overdue reviews: 1" in markdown
