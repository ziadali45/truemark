"""Extension migrations (versions 24+): contracts, amendments, credit.

Split from schema.py at the version seam; ordering and SQL are
unchanged, schema.py concatenates the tuples in version order.
New migrations are appended here.
"""

EXTENSIONS_MIGRATIONS: tuple[tuple[int, str, str], ...] = (
    (
        24,
        "service contracts",
        """
        CREATE TABLE service_contracts (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            customer_id INTEGER NOT NULL REFERENCES customers(id),
            title TEXT NOT NULL,
            starts_on TEXT NOT NULL,
            ends_on TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'draft'
                CHECK (status IN ('draft', 'active', 'suspended', 'expired', 'cancelled')),
            notes TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE contract_items (
            id INTEGER PRIMARY KEY,
            contract_id INTEGER NOT NULL REFERENCES service_contracts(id),
            instrument_id INTEGER NOT NULL REFERENCES instruments(id),
            procedure_id INTEGER REFERENCES procedures(id),
            interval_months INTEGER NOT NULL CHECK (interval_months BETWEEN 1 AND 60),
            price_cents INTEGER NOT NULL DEFAULT 0 CHECK (price_cents >= 0),
            next_due_on TEXT NOT NULL,
            last_job_id INTEGER REFERENCES calibration_jobs(id),
            UNIQUE (contract_id, instrument_id, procedure_id)
        );
        CREATE INDEX idx_contract_items_due ON contract_items (next_due_on);
        """,
    ),
    (
        25,
        "certificate amendment chain",
        """
        ALTER TABLE certificates RENAME TO certificates_old;
        CREATE TABLE certificates (
            id INTEGER PRIMARY KEY,
            job_id INTEGER NOT NULL REFERENCES calibration_jobs(id),
            number TEXT NOT NULL UNIQUE, issued_on TEXT NOT NULL,
            issued_by TEXT NOT NULL,
            result TEXT NOT NULL CHECK (result IN ('pass', 'fail', 'indeterminate')),
            next_due_on TEXT NOT NULL,
            decision_rule TEXT NOT NULL DEFAULT 'guard_band'
                CHECK (decision_rule IN ('guard_band', 'simple')),
            combined_uncertainty TEXT, expanded_uncertainty TEXT,
            coverage_factor TEXT, uncertainty_unit TEXT NOT NULL DEFAULT '',
            supersedes_id INTEGER REFERENCES certificates(id),
            amendment_reason TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'current'
                CHECK (status IN ('current', 'superseded', 'void'))
        );
        INSERT INTO certificates
            (id, job_id, number, issued_on, issued_by, result, next_due_on,
             decision_rule, combined_uncertainty, expanded_uncertainty,
             coverage_factor, uncertainty_unit)
            SELECT id, job_id, number, issued_on, issued_by, result, next_due_on,
             decision_rule, combined_uncertainty, expanded_uncertainty,
             coverage_factor, uncertainty_unit FROM certificates_old;
        CREATE TABLE certificate_budget_components_new (
            id INTEGER PRIMARY KEY,
            certificate_id INTEGER NOT NULL REFERENCES certificates(id),
            name TEXT NOT NULL, kind TEXT NOT NULL, distribution TEXT NOT NULL,
            estimate TEXT NOT NULL, sensitivity TEXT NOT NULL,
            standard_uncertainty TEXT NOT NULL, contribution TEXT NOT NULL,
            source TEXT NOT NULL DEFAULT '', UNIQUE (certificate_id, name)
        );
        INSERT INTO certificate_budget_components_new
            SELECT * FROM certificate_budget_components;
        DROP TABLE certificate_budget_components;
        ALTER TABLE certificate_budget_components_new
            RENAME TO certificate_budget_components;
        CREATE INDEX certificate_budget_certificate_idx
            ON certificate_budget_components (certificate_id);
        DROP TABLE certificates_old;
        CREATE UNIQUE INDEX certificates_current_job_idx
            ON certificates (job_id) WHERE status = 'current';
        """,
    ),
    (
        26,
        "external standard recalibration orders",
        """
        CREATE TABLE standard_orders (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            standard_id INTEGER NOT NULL REFERENCES reference_standards(id),
            vendor TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'draft'
                CHECK (status IN ('draft', 'sent', 'received', 'cancelled')),
            ordered_on TEXT NOT NULL, expected_on TEXT,
            sent_on TEXT, received_on TEXT,
            new_calibrated_on TEXT, new_expires_on TEXT,
            new_traceability_ref TEXT NOT NULL DEFAULT '',
            cost_cents INTEGER NOT NULL DEFAULT 0 CHECK (cost_cents >= 0),
            notes TEXT NOT NULL DEFAULT ''
        );
        CREATE INDEX standard_orders_standard_idx ON standard_orders (standard_id);
        """,
    ),
    (
        27,
        "technician competencies",
        """
        CREATE TABLE technician_competencies (
            id INTEGER PRIMARY KEY,
            technician_id INTEGER NOT NULL REFERENCES technicians(id),
            instrument_type TEXT NOT NULL,
            level INTEGER NOT NULL CHECK (level BETWEEN 1 AND 5),
            assessed_on TEXT NOT NULL, expires_on TEXT NOT NULL,
            assessor TEXT NOT NULL DEFAULT '',
            UNIQUE (technician_id, instrument_type, assessed_on)
        );
        CREATE INDEX competencies_technician_idx
            ON technician_competencies (technician_id, instrument_type);
        """,
    ),
    (
        28,
        "customer credit terms",
        """
        ALTER TABLE customers ADD COLUMN credit_limit_cents INTEGER
            CHECK (credit_limit_cents IS NULL OR credit_limit_cents >= 0);
        ALTER TABLE customers ADD COLUMN payment_terms_days INTEGER NOT NULL
            DEFAULT 30 CHECK (payment_terms_days BETWEEN 0 AND 365);
        ALTER TABLE invoices ADD COLUMN due_on TEXT;
        """,
    ),
    (
        29,
        "capacity planning",
        """
        ALTER TABLE procedures ADD COLUMN estimated_minutes INTEGER NOT NULL
            DEFAULT 60 CHECK (estimated_minutes BETWEEN 1 AND 10080);
        ALTER TABLE technicians ADD COLUMN weekly_capacity_minutes INTEGER NOT NULL
            DEFAULT 2400 CHECK (weekly_capacity_minutes BETWEEN 0 AND 10080);
        """,
    ),
    (
        30,
        "invoice tax snapshot",
        """
        ALTER TABLE invoices ADD COLUMN tax_rate_pct TEXT NOT NULL DEFAULT '0';
        ALTER TABLE invoices ADD COLUMN tax_cents INTEGER NOT NULL DEFAULT 0
            CHECK (tax_cents >= 0);
        """,
    ),
    (
        31,
        "invoice payment reminders",
        """
        CREATE TABLE invoice_reminders (
            id INTEGER PRIMARY KEY,
            invoice_id INTEGER NOT NULL REFERENCES invoices(id),
            level INTEGER NOT NULL CHECK (level BETWEEN 1 AND 3),
            sent_on TEXT NOT NULL,
            sent_by TEXT NOT NULL,
            channel TEXT NOT NULL DEFAULT 'email'
                CHECK (channel IN ('email', 'phone', 'letter', 'other')),
            note TEXT NOT NULL DEFAULT '',
            UNIQUE (invoice_id, level)
        );
        CREATE INDEX invoice_reminders_invoice_idx ON invoice_reminders(invoice_id);
        """,
    ),
    (
        32,
        "lab branches and inter-branch transfers",
        """
        CREATE TABLE branches (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            city TEXT NOT NULL DEFAULT '',
            timezone TEXT NOT NULL DEFAULT '',
            active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
            opened_on TEXT
        );
        ALTER TABLE technicians ADD COLUMN branch_id INTEGER REFERENCES branches(id);
        ALTER TABLE reference_standards ADD COLUMN branch_id INTEGER
            REFERENCES branches(id);
        ALTER TABLE calibration_jobs ADD COLUMN branch_id INTEGER
            REFERENCES branches(id);
        CREATE INDEX technicians_branch_idx ON technicians (branch_id);
        CREATE INDEX standards_branch_idx ON reference_standards (branch_id);
        CREATE INDEX jobs_branch_idx ON calibration_jobs (branch_id, status);
        CREATE TABLE branch_transfers (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            entity_kind TEXT NOT NULL CHECK (entity_kind IN ('standard', 'instrument')),
            standard_id INTEGER REFERENCES reference_standards(id),
            instrument_id INTEGER REFERENCES instruments(id),
            from_branch_id INTEGER NOT NULL REFERENCES branches(id),
            to_branch_id INTEGER NOT NULL REFERENCES branches(id),
            status TEXT NOT NULL DEFAULT 'in_transit'
                CHECK (status IN ('in_transit', 'received', 'cancelled')),
            dispatched_on TEXT NOT NULL,
            dispatched_by TEXT NOT NULL,
            expected_on TEXT,
            received_on TEXT,
            received_by TEXT NOT NULL DEFAULT '',
            condition_on_receipt TEXT NOT NULL DEFAULT ''
                CHECK (condition_on_receipt IN ('', 'good', 'worn', 'damaged')),
            notes TEXT NOT NULL DEFAULT '',
            CHECK (from_branch_id <> to_branch_id),
            CHECK ((entity_kind = 'standard' AND standard_id IS NOT NULL
                    AND instrument_id IS NULL)
                OR (entity_kind = 'instrument' AND instrument_id IS NOT NULL
                    AND standard_id IS NULL))
        );
        CREATE INDEX branch_transfers_status_idx
            ON branch_transfers (status, dispatched_on);
        CREATE INDEX branch_transfers_standard_idx
            ON branch_transfers (standard_id, status);
        CREATE INDEX branch_transfers_instrument_idx
            ON branch_transfers (instrument_id, status);
        """,
    ),
    (
        33,
        "proficiency testing rounds and results",
        """
        CREATE TABLE pt_rounds (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            title TEXT NOT NULL,
            measurand TEXT NOT NULL,
            unit TEXT NOT NULL,
            provider TEXT NOT NULL DEFAULT '',
            assigned_value TEXT NOT NULL,
            assigned_uncertainty TEXT NOT NULL,
            sigma_pt TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'draft'
                CHECK (status IN ('draft', 'open', 'closed')),
            opened_on TEXT,
            closed_on TEXT,
            branch_id INTEGER REFERENCES branches(id)
        );
        CREATE TABLE pt_results (
            id INTEGER PRIMARY KEY,
            round_id INTEGER NOT NULL REFERENCES pt_rounds(id),
            participant_code TEXT NOT NULL,
            participant_name TEXT NOT NULL DEFAULT '',
            is_own_lab INTEGER NOT NULL DEFAULT 0 CHECK (is_own_lab IN (0, 1)),
            value TEXT NOT NULL,
            uncertainty TEXT NOT NULL,
            reported_on TEXT NOT NULL,
            corrective_action TEXT NOT NULL DEFAULT '',
            nonconformance_id INTEGER REFERENCES nonconformances(id),
            UNIQUE (round_id, participant_code)
        );
        CREATE INDEX pt_results_round_idx ON pt_results (round_id, participant_code);
        CREATE INDEX pt_rounds_status_idx ON pt_rounds (status, code);
        """,
    ),
    (
        34,
        "internal audits, findings and CAPA actions",
        """
        CREATE TABLE internal_audits (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            title TEXT NOT NULL,
            scope TEXT NOT NULL,
            lead_auditor TEXT NOT NULL,
            branch_id INTEGER REFERENCES branches(id),
            planned_on TEXT NOT NULL,
            started_on TEXT,
            completed_on TEXT,
            status TEXT NOT NULL DEFAULT 'planned'
                CHECK (status IN ('planned', 'in_progress', 'completed', 'cancelled')),
            conclusion TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE audit_findings (
            id INTEGER PRIMARY KEY,
            audit_id INTEGER NOT NULL REFERENCES internal_audits(id),
            code TEXT NOT NULL UNIQUE,
            clause TEXT NOT NULL DEFAULT '',
            severity TEXT NOT NULL
                CHECK (severity IN ('observation', 'minor', 'major')),
            description TEXT NOT NULL,
            evidence TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'open'
                CHECK (status IN ('open', 'closed')),
            raised_on TEXT NOT NULL,
            closed_on TEXT,
            closure_note TEXT NOT NULL DEFAULT ''
        );
        CREATE INDEX audit_findings_audit_idx ON audit_findings (audit_id, status);
        CREATE TABLE capa_actions (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            finding_id INTEGER REFERENCES audit_findings(id),
            nonconformance_id INTEGER REFERENCES nonconformances(id),
            kind TEXT NOT NULL CHECK (kind IN ('corrective', 'preventive')),
            description TEXT NOT NULL,
            owner TEXT NOT NULL,
            due_on TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'open'
                CHECK (status IN ('open', 'done', 'verified', 'cancelled')),
            completed_on TEXT,
            completion_note TEXT NOT NULL DEFAULT '',
            verified_by TEXT NOT NULL DEFAULT '',
            verified_on TEXT,
            verification_note TEXT NOT NULL DEFAULT ''
        );
        CREATE INDEX capa_actions_status_idx ON capa_actions (status, due_on);
        CREATE INDEX capa_actions_finding_idx ON capa_actions (finding_id, status);
        """,
    ),
    (
        35,
        "controlled documents and revisions",
        """
        CREATE TABLE controlled_documents (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            title TEXT NOT NULL,
            kind TEXT NOT NULL
                CHECK (kind IN ('procedure', 'work_instruction', 'form', 'policy', 'manual')),
            owner TEXT NOT NULL,
            review_interval_months INTEGER NOT NULL DEFAULT 12
                CHECK (review_interval_months BETWEEN 1 AND 60),
            status TEXT NOT NULL DEFAULT 'active'
                CHECK (status IN ('active', 'obsolete')),
            created_on TEXT NOT NULL
        );
        CREATE TABLE document_revisions (
            id INTEGER PRIMARY KEY,
            document_id INTEGER NOT NULL REFERENCES controlled_documents(id),
            revision INTEGER NOT NULL CHECK (revision >= 1),
            summary TEXT NOT NULL,
            author TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'draft'
                CHECK (status IN ('draft', 'approved', 'superseded', 'withdrawn')),
            created_on TEXT NOT NULL,
            approved_by TEXT NOT NULL DEFAULT '',
            approved_on TEXT,
            effective_on TEXT,
            next_review_on TEXT,
            UNIQUE (document_id, revision)
        );
        CREATE INDEX document_revisions_doc_idx
            ON document_revisions (document_id, status);
        """,
    ),
    (
        36,
        "technician certifications, training and procedure authorizations",
        """
        CREATE TABLE technician_certifications (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            technician_id INTEGER NOT NULL REFERENCES technicians(id),
            title TEXT NOT NULL,
            issuer TEXT NOT NULL DEFAULT '',
            issued_on TEXT NOT NULL,
            expires_on TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'active'
                CHECK (status IN ('active', 'revoked')),
            revoked_on TEXT,
            revoke_reason TEXT NOT NULL DEFAULT '',
            CHECK (expires_on > issued_on)
        );
        CREATE INDEX certifications_tech_idx
            ON technician_certifications (technician_id, status, expires_on);
        CREATE TABLE training_records (
            id INTEGER PRIMARY KEY,
            technician_id INTEGER NOT NULL REFERENCES technicians(id),
            course TEXT NOT NULL,
            provider TEXT NOT NULL DEFAULT '',
            completed_on TEXT NOT NULL,
            hours REAL NOT NULL DEFAULT 0 CHECK (hours >= 0),
            outcome TEXT NOT NULL DEFAULT 'attended'
                CHECK (outcome IN ('pass', 'fail', 'attended')),
            certificate_ref TEXT NOT NULL DEFAULT ''
        );
        CREATE INDEX training_tech_idx ON training_records (technician_id, completed_on);
        CREATE TABLE procedure_authorizations (
            id INTEGER PRIMARY KEY,
            technician_id INTEGER NOT NULL REFERENCES technicians(id),
            procedure_id INTEGER NOT NULL REFERENCES procedures(id),
            authorized_on TEXT NOT NULL,
            expires_on TEXT NOT NULL,
            authorized_by TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'active'
                CHECK (status IN ('active', 'suspended', 'revoked')),
            status_reason TEXT NOT NULL DEFAULT '',
            CHECK (expires_on > authorized_on)
        );
        CREATE INDEX authorizations_tech_idx
            ON procedure_authorizations (technician_id, procedure_id, status);
        """,
    ),
    (
        37,
        "customer notification batches and queued notices",
        """
        CREATE TABLE notification_batches (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            kind TEXT NOT NULL
                CHECK (kind IN ('due_reminder', 'certificate_ready', 'overdue_digest')),
            created_on TEXT NOT NULL,
            created_by TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'generated'
                CHECK (status IN ('generated', 'exported')),
            exported_on TEXT
        );
        CREATE TABLE notifications (
            id INTEGER PRIMARY KEY,
            batch_id INTEGER NOT NULL REFERENCES notification_batches(id),
            dedupe_key TEXT NOT NULL UNIQUE,
            recipient TEXT NOT NULL,
            subject TEXT NOT NULL,
            body TEXT NOT NULL,
            entity_type TEXT NOT NULL,
            entity_id INTEGER NOT NULL,
            status TEXT NOT NULL DEFAULT 'queued'
                CHECK (status IN ('queued', 'exported', 'acknowledged')),
            acknowledged_on TEXT
        );
        CREATE INDEX notifications_batch_idx ON notifications (batch_id, status);
        """,
    ),
    (
        38,
        "scheduled report snapshots",
        """
        CREATE TABLE report_snapshots (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            kind TEXT NOT NULL
                CHECK (kind IN ('lab_summary', 'operations', 'quality')),
            as_of TEXT NOT NULL,
            payload TEXT NOT NULL,
            created_by TEXT NOT NULL
        );
        CREATE INDEX report_snapshots_kind_idx ON report_snapshots (kind, as_of);
        """,
    ),
    (
        39,
        "procedure revisions",
        """
        CREATE TABLE procedure_revisions (
            id INTEGER PRIMARY KEY,
            procedure_id INTEGER NOT NULL REFERENCES procedures(id),
            revision_no INTEGER NOT NULL CHECK (revision_no >= 1),
            summary TEXT NOT NULL,
            effective_on TEXT,
            approved_by TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'draft'
                CHECK (status IN ('draft', 'effective', 'superseded')),
            UNIQUE (procedure_id, revision_no)
        );
        CREATE INDEX procedure_revisions_proc_idx
            ON procedure_revisions (procedure_id, status);
        """,
    ),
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
)
