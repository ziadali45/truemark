"""Round-7 migrations, late part (versions 76-78).

Split from schema_round7 at the version seam so no schema module
grows past the size cap; schema.py concatenates the tuples in
version order. SQL is unchanged by the move — migrations are
never edited after release.
"""

ROUND7_LATE_MIGRATIONS: tuple[tuple[int, str, str], ...] = (
    (
        76,
        "recall cases and affected parties",
        """
        CREATE TABLE recall_cases (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            finding_id INTEGER NOT NULL REFERENCES standard_findings(id),
            status TEXT NOT NULL DEFAULT 'open'
                CHECK (status IN ('open', 'closed')),
            opened_by TEXT NOT NULL,
            opened_on TEXT NOT NULL,
            due_on TEXT NOT NULL,
            closed_by TEXT NOT NULL DEFAULT '',
            closed_on TEXT,
            resolution TEXT NOT NULL DEFAULT '',
            CHECK (due_on >= opened_on),
            CHECK (closed_on IS NULL OR closed_on >= opened_on)
        );
        CREATE INDEX recall_cases_finding_idx ON recall_cases (finding_id, status);
        CREATE INDEX recall_cases_due_idx ON recall_cases (status, due_on);
        CREATE TABLE recall_parties (
            id INTEGER PRIMARY KEY,
            case_id INTEGER NOT NULL REFERENCES recall_cases(id),
            customer_code TEXT NOT NULL,
            instrument_code TEXT NOT NULL,
            job_code TEXT NOT NULL,
            certificate_number TEXT NOT NULL DEFAULT '',
            notified_on TEXT,
            notified_by TEXT NOT NULL DEFAULT '',
            channel TEXT NOT NULL DEFAULT ''
                CHECK (channel IN ('', 'email', 'phone', 'letter', 'portal')),
            acknowledged_on TEXT,
            acknowledged_by TEXT NOT NULL DEFAULT '',
            return_status TEXT NOT NULL DEFAULT 'pending'
                CHECK (return_status IN
                    ('pending', 'returned', 'recalibrated', 'waived', 'not_required')),
            returned_on TEXT,
            recalibrated_on TEXT,
            disposition_note TEXT NOT NULL DEFAULT '',
            UNIQUE (case_id, job_code, certificate_number),
            CHECK (acknowledged_on IS NULL OR notified_on IS NOT NULL),
            CHECK (returned_on IS NULL OR acknowledged_on IS NOT NULL),
            CHECK (recalibrated_on IS NULL OR returned_on IS NOT NULL)
        );
        CREATE INDEX recall_parties_case_idx ON recall_parties (case_id, return_status);
        CREATE INDEX recall_parties_customer_idx
            ON recall_parties (customer_code, case_id);
        """,
    ),
    (
        77,
        "asset depreciation policies and disposal write-offs",
        """
        CREATE TABLE asset_depreciation_policies (
            id INTEGER PRIMARY KEY,
            asset_id INTEGER NOT NULL UNIQUE REFERENCES equipment_assets(id),
            method TEXT NOT NULL
                CHECK (method IN ('straight_line', 'declining_balance')),
            annual_rate_bps INTEGER NOT NULL DEFAULT 0
                CHECK (annual_rate_bps BETWEEN 0 AND 10000),
            set_by TEXT NOT NULL,
            set_on TEXT NOT NULL,
            CHECK (method = 'declining_balance' OR annual_rate_bps = 0),
            CHECK (method = 'straight_line' OR annual_rate_bps > 0)
        );
        CREATE TABLE asset_write_offs (
            id INTEGER PRIMARY KEY,
            asset_id INTEGER NOT NULL UNIQUE REFERENCES equipment_assets(id),
            method TEXT NOT NULL
                CHECK (method IN ('straight_line', 'declining_balance')),
            disposed_on TEXT NOT NULL,
            book_value_cents INTEGER NOT NULL CHECK (book_value_cents >= 0),
            proceeds_cents INTEGER NOT NULL CHECK (proceeds_cents >= 0),
            gain_loss_cents INTEGER NOT NULL,
            recorded_by TEXT NOT NULL
        );
        CREATE INDEX asset_write_offs_disposed_idx
            ON asset_write_offs (disposed_on, asset_id);
        """,
    ),
    (
        78,
        "promise-to-pay tracking and audit programme entries",
        """
        CREATE TABLE invoice_promises (
            id INTEGER PRIMARY KEY,
            invoice_id INTEGER NOT NULL REFERENCES invoices(id),
            promised_on TEXT NOT NULL,
            amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
            status TEXT NOT NULL DEFAULT 'pending'
                CHECK (status IN ('pending', 'kept', 'broken', 'cancelled')),
            recorded_by TEXT NOT NULL,
            recorded_on TEXT NOT NULL,
            resolved_on TEXT,
            resolved_by TEXT NOT NULL DEFAULT '',
            note TEXT NOT NULL DEFAULT '',
            CHECK (promised_on >= recorded_on),
            CHECK (resolved_on IS NULL OR resolved_on >= recorded_on),
            CHECK ((status = 'pending') = (resolved_on IS NULL))
        );
        CREATE INDEX invoice_promises_invoice_idx
            ON invoice_promises (invoice_id, status, promised_on);
        CREATE INDEX invoice_promises_due_idx
            ON invoice_promises (status, promised_on);
        CREATE TABLE audit_programme_entries (
            id INTEGER PRIMARY KEY,
            year INTEGER NOT NULL CHECK (year BETWEEN 2000 AND 2100),
            area TEXT NOT NULL,
            clause TEXT NOT NULL DEFAULT '',
            branch_id INTEGER REFERENCES branches(id),
            risk TEXT NOT NULL
                CHECK (risk IN ('low', 'medium', 'high', 'critical')),
            frequency_months INTEGER NOT NULL
                CHECK (frequency_months IN (1, 2, 3, 4, 6, 12)),
            owner TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'planned'
                CHECK (status IN
                    ('planned', 'scheduled', 'completed', 'cancelled')),
            first_planned_on TEXT NOT NULL,
            created_by TEXT NOT NULL,
            UNIQUE (year, area, clause, branch_id),
            CHECK (substr(first_planned_on, 1, 4) = CAST(year AS TEXT))
        );
        CREATE INDEX audit_programme_entries_year_idx
            ON audit_programme_entries (year, status, first_planned_on);
        CREATE INDEX audit_programme_entries_risk_idx
            ON audit_programme_entries (risk, frequency_months);
        """,
    ),
)
