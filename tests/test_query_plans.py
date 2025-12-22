"""Query-plan audit: hot lookups search an index, never scan.

Each query below is copied from the domain code that runs it
(certificate amendment, credit check, supplier evaluation,
price resolution, validation register, technician load). The
assertions pin the index name SQLite chooses, so dropping or
renaming an index fails here instead of slowing a queue report
months later. Queries whose shape cannot use an index — the
``(? IS NULL OR col = ?)`` optional-filter pattern — are not
pinned; they scan by design until rewritten with dynamic
clauses, and no index is kept for them.
"""

import pytest

from truemark.store import Store

PLANS = (
    (
        "SELECT * FROM certificates WHERE job_id = 1 AND status = 'current'",
        "certificates_job_status_idx",
    ),
    (
        "SELECT * FROM invoices WHERE customer_id = 1 AND status = 'issued'",
        "invoices_customer_status_idx",
    ),
    (
        "SELECT * FROM subcontract_orders WHERE subcontractor_id = 1"
        " AND status = 'returned' AND returned_on BETWEEN '2026-01-01' AND '2026-12-31'",
        "subcontract_orders_lab_idx",
    ),
    (
        "SELECT * FROM price_lists WHERE status = 'active'"
        " AND effective_from <= '2027-01-01' ORDER BY effective_from DESC",
        "price_lists_status_from_idx",
    ),
    (
        "SELECT * FROM method_validations WHERE status IN ('planned', 'running')"
        " AND due_on < '2027-01-01' ORDER BY due_on",
        "method_validations_due_idx",
    ),
    (
        "SELECT * FROM calibration_jobs"
        " WHERE technician_id = 1 AND status IN ('scheduled', 'in_progress')",
        "jobs_technician_status_idx",
    ),
    (
        "SELECT * FROM subcontractor_audits"
        " WHERE status IN ('planned', 'scheduled') AND due_on < '2027-01-01'",
        "subcontractor_audits_due_idx",
    ),
    (
        "SELECT * FROM escalation_clauses WHERE contract_id = 1 AND status = 'active'",
        "escalation_clauses_contract_idx",
    ),
)


@pytest.mark.parametrize(("query", "index"), PLANS)
def test_hot_query_uses_its_index(store: Store, query: str, index: str) -> None:
    details = [str(row[3]) for row in store.query_all(f"EXPLAIN QUERY PLAN {query}")]
    assert any("SEARCH" in detail and index in detail for detail in details), details
    assert not any(detail.startswith("SCAN") for detail in details), details
