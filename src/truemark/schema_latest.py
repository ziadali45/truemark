"""Latest migrations (versions 40+): currency, subcontracting, risks.

Split from schema_extensions at the version seam; ordering and SQL
are unchanged, schema.py concatenates the tuples in version order.
New migrations are appended here.
"""

LATEST_MIGRATIONS: tuple[tuple[int, str, str], ...] = (
    (
        40,
        "multi-currency invoicing",
        """
        ALTER TABLE invoices ADD COLUMN currency TEXT NOT NULL DEFAULT 'EGP';
        CREATE TABLE exchange_rates (
            id INTEGER PRIMARY KEY,
            from_currency TEXT NOT NULL,
            to_currency TEXT NOT NULL,
            rate TEXT NOT NULL,
            effective_on TEXT NOT NULL,
            recorded_by TEXT NOT NULL,
            UNIQUE (from_currency, to_currency, effective_on),
            CHECK (from_currency <> to_currency)
        );
        CREATE INDEX exchange_rates_pair_idx
            ON exchange_rates (from_currency, to_currency, effective_on);
        """,
    ),
    (
        41,
        "subcontracted calibration",
        """
        CREATE TABLE subcontractors (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            accreditation TEXT NOT NULL DEFAULT '',
            active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1))
        );
        CREATE TABLE subcontract_orders (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            job_id INTEGER NOT NULL REFERENCES calibration_jobs(id),
            subcontractor_id INTEGER NOT NULL REFERENCES subcontractors(id),
            sent_on TEXT NOT NULL,
            promised_on TEXT,
            returned_on TEXT,
            result TEXT NOT NULL DEFAULT ''
                CHECK (result IN ('', 'pass', 'fail', 'indeterminate')),
            certificate_ref TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'sent'
                CHECK (status IN ('sent', 'returned', 'cancelled'))
        );
        CREATE INDEX subcontract_orders_job_idx ON subcontract_orders (job_id);
        CREATE INDEX subcontract_orders_status_idx
            ON subcontract_orders (status, promised_on);
        """,
    ),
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
    (
        44,
        "calibration interval reviews",
        """
        CREATE TABLE interval_reviews (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            instrument_id INTEGER NOT NULL REFERENCES instruments(id),
            reviewed_on TEXT NOT NULL,
            reviewed_by TEXT NOT NULL,
            current_months INTEGER NOT NULL CHECK (current_months BETWEEN 1 AND 120),
            recommended_months INTEGER NOT NULL
                CHECK (recommended_months BETWEEN 1 AND 120),
            action TEXT NOT NULL CHECK (action IN ('extend', 'shorten', 'keep')),
            worst_ratio TEXT NOT NULL,
            jobs_considered INTEGER NOT NULL CHECK (jobs_considered >= 0),
            rationale TEXT NOT NULL DEFAULT '',
            decision TEXT NOT NULL DEFAULT 'pending'
                CHECK (decision IN ('pending', 'applied', 'rejected')),
            decided_by TEXT NOT NULL DEFAULT '',
            decided_on TEXT,
            decision_note TEXT NOT NULL DEFAULT ''
        );
        CREATE INDEX interval_reviews_instrument_idx
            ON interval_reviews (instrument_id, reviewed_on);
        CREATE INDEX interval_reviews_decision_idx
            ON interval_reviews (decision, reviewed_on);
        """,
    ),
    (
        45,
        "measurement equipment assets",
        """
        CREATE TABLE equipment_assets (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            category TEXT NOT NULL,
            serial TEXT NOT NULL DEFAULT '',
            supplier TEXT NOT NULL DEFAULT '',
            acquired_on TEXT NOT NULL,
            cost_cents INTEGER NOT NULL CHECK (cost_cents >= 0),
            useful_life_months INTEGER NOT NULL
                CHECK (useful_life_months BETWEEN 1 AND 600),
            salvage_cents INTEGER NOT NULL DEFAULT 0 CHECK (salvage_cents >= 0),
            branch_id INTEGER REFERENCES branches(id),
            status TEXT NOT NULL DEFAULT 'in_service'
                CHECK (status IN ('in_service', 'maintenance', 'retired', 'disposed')),
            disposed_on TEXT,
            disposal_method TEXT NOT NULL DEFAULT ''
                CHECK (disposal_method IN ('', 'sold', 'scrapped', 'donated', 'returned')),
            disposal_proceeds_cents INTEGER NOT NULL DEFAULT 0
                CHECK (disposal_proceeds_cents >= 0),
            notes TEXT NOT NULL DEFAULT ''
        );
        CREATE INDEX equipment_assets_status_idx
            ON equipment_assets (status, category);
        CREATE TABLE asset_events (
            id INTEGER PRIMARY KEY,
            asset_id INTEGER NOT NULL REFERENCES equipment_assets(id),
            kind TEXT NOT NULL
                CHECK (kind IN ('acquired', 'maintenance_start', 'maintenance_end',
                                'retired', 'disposed', 'returned_to_service')),
            occurred_on TEXT NOT NULL,
            recorded_by TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            cost_cents INTEGER NOT NULL DEFAULT 0 CHECK (cost_cents >= 0)
        );
        CREATE INDEX asset_events_asset_idx ON asset_events (asset_id, occurred_on);
        """,
    ),
    (
        46,
        "accreditation scope and CMC tables",
        """
        CREATE TABLE accreditation_scopes (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            parameter TEXT NOT NULL,
            instrument_type TEXT NOT NULL DEFAULT '',
            range_low TEXT NOT NULL,
            range_high TEXT NOT NULL,
            unit TEXT NOT NULL,
            cmc_value TEXT NOT NULL,
            cmc_kind TEXT NOT NULL DEFAULT 'absolute'
                CHECK (cmc_kind IN ('absolute', 'relative_ppm')),
            coverage_factor TEXT NOT NULL DEFAULT '2',
            branch_id INTEGER REFERENCES branches(id),
            valid_from TEXT NOT NULL,
            valid_to TEXT,
            status TEXT NOT NULL DEFAULT 'active'
                CHECK (status IN ('active', 'suspended', 'withdrawn')),
            accrediting_body TEXT NOT NULL DEFAULT '',
            certificate_ref TEXT NOT NULL DEFAULT ''
        );
        CREATE INDEX accreditation_scopes_parameter_idx
            ON accreditation_scopes (parameter, status);
        CREATE TABLE scope_assessments (
            id INTEGER PRIMARY KEY,
            scope_id INTEGER NOT NULL REFERENCES accreditation_scopes(id),
            assessed_on TEXT NOT NULL,
            assessor TEXT NOT NULL,
            outcome TEXT NOT NULL
                CHECK (outcome IN ('confirmed', 'extended', 'reduced', 'suspended')),
            note TEXT NOT NULL DEFAULT '',
            next_assessment_on TEXT
        );
        CREATE INDEX scope_assessments_scope_idx
            ON scope_assessments (scope_id, assessed_on);
        """,
    ),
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
    (
        50,
        "retention policies and legal holds",
        """
        CREATE TABLE retention_policies (
            id INTEGER PRIMARY KEY,
            record_type TEXT NOT NULL UNIQUE,
            retention_years INTEGER NOT NULL CHECK (retention_years BETWEEN 1 AND 50),
            basis TEXT NOT NULL DEFAULT '',
            updated_on TEXT NOT NULL,
            updated_by TEXT NOT NULL
        );
        CREATE TABLE legal_holds (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            record_type TEXT NOT NULL,
            record_id INTEGER,
            customer_id INTEGER REFERENCES customers(id),
            reason TEXT NOT NULL,
            placed_on TEXT NOT NULL,
            placed_by TEXT NOT NULL,
            released_on TEXT,
            released_by TEXT NOT NULL DEFAULT '',
            release_reason TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'active'
                CHECK (status IN ('active', 'released'))
        );
        CREATE INDEX legal_holds_record_idx
            ON legal_holds (record_type, record_id, status);
        CREATE INDEX legal_holds_customer_idx ON legal_holds (customer_id, status);
        CREATE TABLE archive_batches (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            record_type TEXT NOT NULL,
            as_of TEXT NOT NULL,
            retention_years INTEGER NOT NULL,
            eligible INTEGER NOT NULL DEFAULT 0,
            held INTEGER NOT NULL DEFAULT 0,
            archived INTEGER NOT NULL DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'assessed'
                CHECK (status IN ('assessed', 'approved', 'completed', 'rejected')),
            assessed_by TEXT NOT NULL,
            approved_by TEXT NOT NULL DEFAULT '',
            completed_on TEXT,
            note TEXT NOT NULL DEFAULT ''
        );
        """,
    ),
    (
        51,
        "certificate verification codes",
        """
        CREATE TABLE verification_codes (
            id INTEGER PRIMARY KEY,
            certificate_id INTEGER NOT NULL REFERENCES certificates(id),
            code TEXT NOT NULL UNIQUE,
            check_digits TEXT NOT NULL,
            issued_on TEXT NOT NULL,
            issued_by TEXT NOT NULL,
            revoked_on TEXT,
            revoked_by TEXT NOT NULL DEFAULT '',
            revoke_reason TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'active'
                CHECK (status IN ('active', 'revoked'))
        );
        CREATE INDEX verification_codes_certificate_idx
            ON verification_codes (certificate_id, status);
        CREATE TABLE verification_checks (
            id INTEGER PRIMARY KEY,
            verification_code_id INTEGER REFERENCES verification_codes(id),
            presented_code TEXT NOT NULL,
            checked_on TEXT NOT NULL,
            outcome TEXT NOT NULL
                CHECK (outcome IN ('valid', 'revoked', 'superseded', 'void', 'unknown')),
            channel TEXT NOT NULL DEFAULT ''
        );
        CREATE INDEX verification_checks_code_idx
            ON verification_checks (verification_code_id, checked_on);
        """,
    ),
    (
        52,
        "batch job operations",
        """
        CREATE TABLE job_batches (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            operation TEXT NOT NULL
                CHECK (operation IN ('transition', 'assign', 'promise')),
            target_status TEXT NOT NULL DEFAULT '',
            technician_id INTEGER REFERENCES technicians(id),
            promised_on TEXT,
            created_on TEXT NOT NULL,
            created_by TEXT NOT NULL,
            run_on TEXT,
            status TEXT NOT NULL DEFAULT 'draft'
                CHECK (status IN ('draft', 'completed', 'partial', 'failed')),
            succeeded INTEGER NOT NULL DEFAULT 0,
            failed INTEGER NOT NULL DEFAULT 0,
            note TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE job_batch_items (
            id INTEGER PRIMARY KEY,
            batch_id INTEGER NOT NULL REFERENCES job_batches(id),
            job_id INTEGER NOT NULL REFERENCES calibration_jobs(id),
            position INTEGER NOT NULL,
            outcome TEXT NOT NULL DEFAULT 'pending'
                CHECK (outcome IN ('pending', 'succeeded', 'failed', 'skipped')),
            error_code TEXT NOT NULL DEFAULT '',
            error_detail TEXT NOT NULL DEFAULT '',
            UNIQUE (batch_id, job_id)
        );
        CREATE INDEX job_batch_items_batch_idx
            ON job_batch_items (batch_id, position);
        """,
    ),
    (
        53,
        "demand forecasts by procedure",
        """
        CREATE TABLE demand_forecasts (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            generated_on TEXT NOT NULL,
            generated_by TEXT NOT NULL,
            horizon_months INTEGER NOT NULL CHECK (horizon_months BETWEEN 1 AND 24),
            history_months INTEGER NOT NULL CHECK (history_months BETWEEN 1 AND 36),
            status TEXT NOT NULL DEFAULT 'draft'
                CHECK (status IN ('draft', 'approved', 'superseded')),
            note TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE demand_forecast_lines (
            id INTEGER PRIMARY KEY,
            forecast_id INTEGER NOT NULL REFERENCES demand_forecasts(id),
            procedure_id INTEGER NOT NULL REFERENCES procedures(id),
            period TEXT NOT NULL,
            expected_jobs TEXT NOT NULL,
            low_jobs TEXT NOT NULL,
            high_jobs TEXT NOT NULL,
            expected_minutes INTEGER NOT NULL DEFAULT 0,
            basis_jobs INTEGER NOT NULL DEFAULT 0,
            UNIQUE (forecast_id, procedure_id, period)
        );
        CREATE INDEX demand_forecast_lines_forecast_idx
            ON demand_forecast_lines (forecast_id, period, procedure_id);
        """,
    ),
    (
        54,
        "technician roster and leave",
        """
        CREATE TABLE lab_holidays (
            id INTEGER PRIMARY KEY,
            holiday_on TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            recorded_by TEXT NOT NULL
        );
        CREATE TABLE technician_leave (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            technician_id INTEGER NOT NULL REFERENCES technicians(id),
            kind TEXT NOT NULL
                CHECK (kind IN ('annual', 'sick', 'training', 'other')),
            starts_on TEXT NOT NULL,
            ends_on TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'requested'
                CHECK (status IN ('requested', 'approved', 'rejected', 'cancelled')),
            requested_by TEXT NOT NULL,
            decided_by TEXT NOT NULL DEFAULT '',
            note TEXT NOT NULL DEFAULT '',
            CHECK (ends_on >= starts_on)
        );
        CREATE INDEX technician_leave_technician_idx
            ON technician_leave (technician_id, starts_on, ends_on);
        """,
    ),
    (
        55,
        "versioned price lists",
        """
        CREATE TABLE price_lists (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            effective_from TEXT NOT NULL,
            effective_to TEXT,
            status TEXT NOT NULL DEFAULT 'draft'
                CHECK (status IN ('draft', 'active', 'retired')),
            created_by TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            CHECK (effective_to IS NULL OR effective_to >= effective_from)
        );
        CREATE TABLE price_list_items (
            id INTEGER PRIMARY KEY,
            price_list_id INTEGER NOT NULL REFERENCES price_lists(id),
            procedure_id INTEGER NOT NULL REFERENCES procedures(id),
            price_cents INTEGER NOT NULL CHECK (price_cents >= 0),
            UNIQUE (price_list_id, procedure_id)
        );
        CREATE INDEX price_list_items_list_idx
            ON price_list_items (price_list_id, procedure_id);
        """,
    ),
)
