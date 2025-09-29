"""Partner migrations (versions 47-49): SLA, complaints, suppliers.

Split from schema_latest at the version seam; ordering and SQL are
unchanged, schema.py concatenates the tuples in version order.
"""

PARTNER_MIGRATIONS: tuple[tuple[int, str, str], ...] = (
    (
        47,
        "contract SLA terms and credits",
        """
        CREATE TABLE sla_terms (
            id INTEGER PRIMARY KEY,
            contract_id INTEGER NOT NULL UNIQUE REFERENCES service_contracts(id),
            turnaround_days INTEGER NOT NULL CHECK (turnaround_days BETWEEN 1 AND 365),
            credit_pct_per_late_day TEXT NOT NULL,
            cap_pct TEXT NOT NULL,
            grace_days INTEGER NOT NULL DEFAULT 0 CHECK (grace_days BETWEEN 0 AND 30),
            agreed_on TEXT NOT NULL,
            agreed_by TEXT NOT NULL
        );
        CREATE TABLE sla_credits (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            contract_id INTEGER NOT NULL REFERENCES service_contracts(id),
            period_start TEXT NOT NULL,
            period_end TEXT NOT NULL,
            jobs_considered INTEGER NOT NULL CHECK (jobs_considered >= 0),
            late_jobs INTEGER NOT NULL CHECK (late_jobs >= 0),
            late_days INTEGER NOT NULL CHECK (late_days >= 0),
            period_value_cents INTEGER NOT NULL CHECK (period_value_cents >= 0),
            credit_cents INTEGER NOT NULL CHECK (credit_cents >= 0),
            status TEXT NOT NULL DEFAULT 'assessed'
                CHECK (status IN ('assessed', 'issued', 'applied', 'waived')),
            assessed_on TEXT NOT NULL,
            assessed_by TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            UNIQUE (contract_id, period_start, period_end)
        );
        CREATE INDEX sla_credits_contract_idx ON sla_credits (contract_id, status);
        """,
    ),
    (
        48,
        "customer complaints workflow",
        """
        CREATE TABLE complaints (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            customer_id INTEGER NOT NULL REFERENCES customers(id),
            job_id INTEGER REFERENCES calibration_jobs(id),
            certificate_id INTEGER REFERENCES certificates(id),
            received_on TEXT NOT NULL,
            channel TEXT NOT NULL
                CHECK (channel IN ('email', 'phone', 'letter', 'audit', 'portal')),
            category TEXT NOT NULL
                CHECK (category IN ('result', 'turnaround', 'certificate',
                                    'billing', 'communication', 'other')),
            severity TEXT NOT NULL DEFAULT 'minor'
                CHECK (severity IN ('minor', 'major', 'critical')),
            description TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'received'
                CHECK (status IN ('received', 'acknowledged', 'investigating',
                                  'responded', 'closed', 'rejected')),
            owner TEXT NOT NULL DEFAULT '', acknowledged_on TEXT,
            response_due_on TEXT, responded_on TEXT, closed_on TEXT,
            response TEXT NOT NULL DEFAULT '', root_cause TEXT NOT NULL DEFAULT '',
            corrective_action TEXT NOT NULL DEFAULT '',
            satisfaction INTEGER CHECK (satisfaction BETWEEN 1 AND 5)
        );
        CREATE INDEX complaints_status_idx ON complaints (status, response_due_on);
        CREATE INDEX complaints_customer_idx ON complaints (customer_id, received_on);
        CREATE TABLE complaint_events (
            id INTEGER PRIMARY KEY,
            complaint_id INTEGER NOT NULL REFERENCES complaints(id),
            kind TEXT NOT NULL,
            occurred_on TEXT NOT NULL,
            recorded_by TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT ''
        );
        CREATE INDEX complaint_events_idx ON complaint_events (complaint_id, occurred_on);
        """,
    ),
    (
        49,
        "supplier evaluations for subcontractors",
        """
        CREATE TABLE supplier_evaluations (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            subcontractor_id INTEGER NOT NULL REFERENCES subcontractors(id),
            evaluated_on TEXT NOT NULL,
            evaluated_by TEXT NOT NULL,
            period_start TEXT NOT NULL,
            period_end TEXT NOT NULL,
            quality_score INTEGER NOT NULL CHECK (quality_score BETWEEN 1 AND 5),
            turnaround_score INTEGER NOT NULL CHECK (turnaround_score BETWEEN 1 AND 5),
            communication_score INTEGER NOT NULL
                CHECK (communication_score BETWEEN 1 AND 5),
            price_score INTEGER NOT NULL CHECK (price_score BETWEEN 1 AND 5),
            overall_score TEXT NOT NULL,
            outcome TEXT NOT NULL
                CHECK (outcome IN ('approved', 'conditional', 'suspended', 'rejected')),
            orders_considered INTEGER NOT NULL DEFAULT 0,
            late_orders INTEGER NOT NULL DEFAULT 0,
            failed_orders INTEGER NOT NULL DEFAULT 0,
            findings TEXT NOT NULL DEFAULT '',
            next_evaluation_on TEXT
        );
        CREATE INDEX supplier_evaluations_sub_idx
            ON supplier_evaluations (subcontractor_id, evaluated_on);
        CREATE TABLE supplier_approvals (
            id INTEGER PRIMARY KEY,
            subcontractor_id INTEGER NOT NULL UNIQUE REFERENCES subcontractors(id),
            status TEXT NOT NULL DEFAULT 'approved'
                CHECK (status IN ('approved', 'conditional', 'suspended', 'rejected')),
            approved_until TEXT,
            conditions TEXT NOT NULL DEFAULT '',
            updated_on TEXT NOT NULL,
            updated_by TEXT NOT NULL
        );
        """,
    ),
)
