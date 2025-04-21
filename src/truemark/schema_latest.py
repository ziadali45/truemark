"""Latest migrations (versions 42+): risks and customer feedback.

Split from schema_extensions at the version seam; ordering and SQL
are unchanged, schema.py concatenates the tuples in version order.
New migrations are appended here.
"""

LATEST_MIGRATIONS: tuple[tuple[int, str, str], ...] = (
    (
        42,
        "risk register",
        """
        CREATE TABLE risks (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            title TEXT NOT NULL,
            category TEXT NOT NULL
                CHECK (category IN ('technical', 'commercial', 'compliance',
                                    'operational', 'safety')),
            likelihood INTEGER NOT NULL CHECK (likelihood BETWEEN 1 AND 5),
            impact INTEGER NOT NULL CHECK (impact BETWEEN 1 AND 5),
            owner TEXT NOT NULL,
            mitigation TEXT NOT NULL DEFAULT '',
            review_on TEXT,
            status TEXT NOT NULL DEFAULT 'open'
                CHECK (status IN ('open', 'mitigated', 'closed'))
        );
        CREATE INDEX risks_status_idx ON risks (status, review_on);
        """,
    ),
    (
        43,
        "customer feedback",
        """
        CREATE TABLE customer_feedback (
            id INTEGER PRIMARY KEY,
            customer_id INTEGER NOT NULL REFERENCES customers(id),
            job_id INTEGER REFERENCES calibration_jobs(id),
            received_on TEXT NOT NULL,
            channel TEXT NOT NULL
                CHECK (channel IN ('survey', 'email', 'phone', 'complaint', 'audit')),
            score INTEGER CHECK (score BETWEEN 1 AND 5),
            comment TEXT NOT NULL DEFAULT '',
            follow_up TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'open'
                CHECK (status IN ('open', 'actioned', 'closed'))
        );
        CREATE INDEX customer_feedback_customer_idx
            ON customer_feedback (customer_id, received_on);
        """,
    ),
)
