"""Round-7 migrations (versions 64+).

Appended after schema_round6; schema.py concatenates the tuples
in version order. New migrations are appended here, never edited
after release.
"""

ROUND7_MIGRATIONS: tuple[tuple[int, str, str], ...] = (
    (
        64,
        "structured error event log",
        """
        CREATE TABLE error_events (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL,
            command TEXT NOT NULL,
            message TEXT NOT NULL,
            actor TEXT NOT NULL DEFAULT '',
            exit_code INTEGER NOT NULL CHECK (exit_code IN (1, 2)),
            occurred_at TEXT NOT NULL
        );
        CREATE INDEX error_events_code_idx ON error_events (code, occurred_at);
        CREATE INDEX error_events_command_idx ON error_events (command, occurred_at);
        CREATE INDEX error_events_time_idx ON error_events (occurred_at, id);
        """,
    ),
    (
        65,
        "procedure execution checklists",
        """
        CREATE TABLE checklist_templates (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            procedure_id INTEGER NOT NULL REFERENCES procedures(id),
            name TEXT NOT NULL,
            active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
            created_by TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT ''
        );
        CREATE INDEX checklist_templates_procedure_idx
            ON checklist_templates (procedure_id, active);
        CREATE TABLE checklist_steps (
            id INTEGER PRIMARY KEY,
            template_id INTEGER NOT NULL REFERENCES checklist_templates(id),
            position INTEGER NOT NULL CHECK (position >= 1),
            title TEXT NOT NULL,
            instruction TEXT NOT NULL DEFAULT '',
            required INTEGER NOT NULL DEFAULT 1 CHECK (required IN (0, 1)),
            UNIQUE (template_id, position),
            UNIQUE (template_id, title)
        );
        CREATE TABLE job_checklists (
            id INTEGER PRIMARY KEY,
            job_id INTEGER NOT NULL REFERENCES calibration_jobs(id),
            template_id INTEGER NOT NULL REFERENCES checklist_templates(id),
            status TEXT NOT NULL DEFAULT 'open'
                CHECK (status IN ('open', 'completed')),
            started_by TEXT NOT NULL,
            started_on TEXT NOT NULL,
            completed_on TEXT,
            UNIQUE (job_id, template_id),
            CHECK (completed_on IS NULL OR completed_on >= started_on)
        );
        CREATE INDEX job_checklists_job_idx ON job_checklists (job_id, status);
        CREATE TABLE job_checklist_signoffs (
            id INTEGER PRIMARY KEY,
            job_checklist_id INTEGER NOT NULL REFERENCES job_checklists(id),
            step_id INTEGER NOT NULL REFERENCES checklist_steps(id),
            result TEXT NOT NULL CHECK (result IN ('pass', 'fail', 'na')),
            signed_by TEXT NOT NULL,
            signed_on TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            UNIQUE (job_checklist_id, step_id)
        );
        CREATE INDEX job_checklist_signoffs_idx
            ON job_checklist_signoffs (job_checklist_id, step_id);
        """,
    ),
    (
        66,
        "measurement data-entry validation rules",
        """
        ALTER TABLE measurement_points ADD COLUMN parameter TEXT NOT NULL DEFAULT '';
        ALTER TABLE procedure_points ADD COLUMN parameter TEXT NOT NULL DEFAULT '';
        CREATE TABLE entry_rules (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            parameter TEXT NOT NULL,
            range_low TEXT NOT NULL,
            range_high TEXT NOT NULL,
            unit TEXT NOT NULL,
            resolution TEXT,
            sig_digits INTEGER CHECK (sig_digits BETWEEN 1 AND 15),
            active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
            created_by TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            CHECK (CAST(range_high AS REAL) > CAST(range_low AS REAL)),
            CHECK (resolution IS NULL OR CAST(resolution AS REAL) > 0)
        );
        CREATE UNIQUE INDEX entry_rules_live_idx
            ON entry_rules (parameter, unit) WHERE active = 1;
        CREATE INDEX entry_rules_parameter_idx ON entry_rules (parameter, active);
        """,
    ),
    (
        67,
        "certificate reissue chains",
        """
        ALTER TABLE certificates ADD COLUMN reissue_kind TEXT NOT NULL DEFAULT ''
            CHECK (reissue_kind IN
                ('', 'amendment', 'reissue', 'correction', 'lost', 'damaged'));
        ALTER TABLE certificates ADD COLUMN superseded_on TEXT;
        UPDATE certificates SET reissue_kind = 'amendment'
            WHERE supersedes_id IS NOT NULL;
        CREATE INDEX certificates_supersedes_idx
            ON certificates (supersedes_id);
        CREATE INDEX certificates_status_issued_idx
            ON certificates (status, issued_on);
        """,
    ),
    (
        68,
        "customer portal export packs v2",
        """
        CREATE TABLE portal_exports (
            id INTEGER PRIMARY KEY,
            customer_id INTEGER NOT NULL REFERENCES customers(id),
            format_version INTEGER NOT NULL CHECK (format_version >= 1),
            scope TEXT NOT NULL CHECK (scope IN ('full', 'incremental')),
            generated_on TEXT NOT NULL,
            since_on TEXT,
            generated_by TEXT NOT NULL,
            manifest_json TEXT NOT NULL,
            pack_checksum TEXT NOT NULL,
            item_count INTEGER NOT NULL CHECK (item_count >= 0),
            CHECK (scope = 'full' OR since_on IS NOT NULL)
        );
        CREATE INDEX portal_exports_customer_idx
            ON portal_exports (customer_id, generated_on, id);
        """,
    ),
    (
        69,
        "instrument loan and rental billing",
        """
        CREATE TABLE instrument_loans (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            instrument_id INTEGER NOT NULL REFERENCES instruments(id),
            customer_id INTEGER REFERENCES customers(id),
            branch_id INTEGER REFERENCES branches(id),
            status TEXT NOT NULL DEFAULT 'reserved'
                CHECK (status IN
                    ('reserved', 'active', 'returned', 'invoiced', 'cancelled')),
            rate_kind TEXT NOT NULL CHECK (rate_kind IN ('daily', 'weekly')),
            rate_cents INTEGER NOT NULL CHECK (rate_cents >= 0),
            overdue_rate_cents INTEGER NOT NULL DEFAULT 0
                CHECK (overdue_rate_cents >= 0),
            deposit_cents INTEGER NOT NULL DEFAULT 0 CHECK (deposit_cents >= 0),
            deposit_status TEXT NOT NULL DEFAULT 'held'
                CHECK (deposit_status IN ('held', 'refunded', 'applied')),
            starts_on TEXT NOT NULL,
            due_on TEXT NOT NULL,
            checked_out_on TEXT,
            returned_on TEXT,
            return_condition TEXT NOT NULL DEFAULT ''
                CHECK (return_condition IN ('', 'good', 'damaged', 'lost')),
            damage_cents INTEGER NOT NULL DEFAULT 0 CHECK (damage_cents >= 0),
            invoice_id INTEGER REFERENCES invoices(id),
            created_by TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            CHECK ((customer_id IS NULL) != (branch_id IS NULL)),
            CHECK (due_on > starts_on),
            CHECK (returned_on IS NULL OR checked_out_on IS NOT NULL)
        );
        CREATE UNIQUE INDEX instrument_loans_open_idx
            ON instrument_loans (instrument_id)
            WHERE status IN ('reserved', 'active');
        CREATE INDEX instrument_loans_customer_idx
            ON instrument_loans (customer_id, status);
        CREATE INDEX instrument_loans_branch_idx
            ON instrument_loans (branch_id, status);
        CREATE INDEX instrument_loans_due_idx
            ON instrument_loans (status, due_on);
        CREATE TABLE invoice_lines_new (
            id INTEGER PRIMARY KEY,
            invoice_id INTEGER NOT NULL REFERENCES invoices(id),
            job_id INTEGER UNIQUE REFERENCES calibration_jobs(id),
            loan_id INTEGER UNIQUE REFERENCES instrument_loans(id),
            description TEXT NOT NULL,
            amount_cents INTEGER NOT NULL CHECK (amount_cents >= 0),
            CHECK ((job_id IS NULL) != (loan_id IS NULL))
        );
        INSERT INTO invoice_lines_new
            (id, invoice_id, job_id, description, amount_cents)
            SELECT id, invoice_id, job_id, description, amount_cents
            FROM invoice_lines;
        DROP TABLE invoice_lines;
        ALTER TABLE invoice_lines_new RENAME TO invoice_lines;
        CREATE INDEX invoice_lines_invoice_idx ON invoice_lines (invoice_id);
        """,
    ),
    (
        70,
        "lab shift handover logs",
        """
        CREATE TABLE shift_handovers (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            branch_id INTEGER NOT NULL REFERENCES branches(id),
            shift_date TEXT NOT NULL,
            shift_kind TEXT NOT NULL
                CHECK (shift_kind IN ('day', 'evening', 'night')),
            outgoing_lead TEXT NOT NULL,
            incoming_lead TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'open'
                CHECK (status IN ('open', 'acknowledged', 'closed')),
            summary TEXT NOT NULL DEFAULT '',
            created_by TEXT NOT NULL,
            acknowledged_by TEXT NOT NULL DEFAULT '',
            acknowledged_on TEXT,
            closed_on TEXT,
            UNIQUE (branch_id, shift_date, shift_kind),
            CHECK (outgoing_lead != incoming_lead),
            CHECK (acknowledged_on IS NULL OR acknowledged_on >= shift_date),
            CHECK (closed_on IS NULL OR acknowledged_on IS NOT NULL)
        );
        CREATE INDEX shift_handovers_branch_idx
            ON shift_handovers (branch_id, shift_date, status);
        CREATE INDEX shift_handovers_status_idx
            ON shift_handovers (status, shift_date);
        CREATE TABLE handover_items (
            id INTEGER PRIMARY KEY,
            handover_id INTEGER NOT NULL REFERENCES shift_handovers(id),
            position INTEGER NOT NULL CHECK (position >= 1),
            title TEXT NOT NULL,
            detail TEXT NOT NULL DEFAULT '',
            priority TEXT NOT NULL DEFAULT 'normal'
                CHECK (priority IN ('low', 'normal', 'high', 'critical')),
            status TEXT NOT NULL DEFAULT 'open'
                CHECK (status IN ('open', 'carried', 'resolved')),
            carried_from_item_id INTEGER REFERENCES handover_items(id),
            resolved_by TEXT NOT NULL DEFAULT '',
            resolved_on TEXT,
            resolution TEXT NOT NULL DEFAULT '',
            UNIQUE (handover_id, position)
        );
        CREATE INDEX handover_items_handover_idx
            ON handover_items (handover_id, status, priority);
        CREATE INDEX handover_items_carried_idx
            ON handover_items (carried_from_item_id);
        """,
    ),
    (
        71,
        "quality objectives and KPI measurements",
        """
        CREATE TABLE quality_objectives (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            metric_kind TEXT NOT NULL
                CHECK (metric_kind IN
                    ('manual', 'on_time_pct', 'nc_count', 'complaint_count')),
            unit TEXT NOT NULL DEFAULT '',
            direction TEXT NOT NULL CHECK (direction IN ('higher', 'lower')),
            target_value TEXT NOT NULL,
            threshold_value TEXT NOT NULL,
            period TEXT NOT NULL CHECK (period IN ('monthly', 'quarterly')),
            owner TEXT NOT NULL,
            active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
            created_by TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT ''
        );
        CREATE INDEX quality_objectives_active_idx
            ON quality_objectives (active, metric_kind);
        CREATE TABLE objective_measurements (
            id INTEGER PRIMARY KEY,
            objective_id INTEGER NOT NULL REFERENCES quality_objectives(id),
            period_start TEXT NOT NULL,
            period_end TEXT NOT NULL,
            value TEXT NOT NULL,
            source TEXT NOT NULL CHECK (source IN ('manual', 'computed')),
            recorded_by TEXT NOT NULL,
            recorded_on TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            UNIQUE (objective_id, period_start),
            CHECK (period_end >= period_start)
        );
        CREATE INDEX objective_measurements_idx
            ON objective_measurements (objective_id, period_start);
        """,
    ),
    (
        72,
        "CAPA effectiveness checks",
        """
        CREATE TABLE capa_effectiveness (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            capa_action_id INTEGER NOT NULL REFERENCES capa_actions(id),
            status TEXT NOT NULL DEFAULT 'scheduled'
                CHECK (status IN ('scheduled', 'effective', 'ineffective')),
            due_on TEXT NOT NULL,
            criteria TEXT NOT NULL,
            scheduled_by TEXT NOT NULL,
            scheduled_on TEXT NOT NULL,
            reviewed_by TEXT NOT NULL DEFAULT '',
            reviewed_on TEXT,
            evidence TEXT NOT NULL DEFAULT '',
            reopened_action_id INTEGER REFERENCES capa_actions(id),
            CHECK (due_on > scheduled_on),
            CHECK (reviewed_on IS NULL OR reviewed_on >= scheduled_on)
        );
        CREATE UNIQUE INDEX capa_effectiveness_open_idx
            ON capa_effectiveness (capa_action_id) WHERE status = 'scheduled';
        CREATE INDEX capa_effectiveness_due_idx
            ON capa_effectiveness (status, due_on);
        """,
    ),
    (
        73,
        "document approval chains",
        """
        CREATE TABLE document_approval_chains (
            id INTEGER PRIMARY KEY,
            revision_id INTEGER NOT NULL REFERENCES document_revisions(id),
            status TEXT NOT NULL DEFAULT 'open'
                CHECK (status IN ('open', 'approved', 'rejected', 'cancelled')),
            scheduled_effective_on TEXT,
            started_by TEXT NOT NULL,
            started_on TEXT NOT NULL,
            completed_on TEXT,
            CHECK (scheduled_effective_on IS NULL
                OR scheduled_effective_on >= started_on),
            CHECK (completed_on IS NULL OR completed_on >= started_on)
        );
        CREATE UNIQUE INDEX document_approval_open_idx
            ON document_approval_chains (revision_id) WHERE status = 'open';
        CREATE INDEX document_approval_revision_idx
            ON document_approval_chains (revision_id, status);
        CREATE TABLE document_approval_steps (
            id INTEGER PRIMARY KEY,
            chain_id INTEGER NOT NULL REFERENCES document_approval_chains(id),
            position INTEGER NOT NULL CHECK (position >= 1),
            role TEXT NOT NULL CHECK (role IN ('reviewer', 'approver')),
            assignee TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending'
                CHECK (status IN ('pending', 'approved', 'rejected', 'skipped')),
            due_on TEXT NOT NULL,
            decided_by TEXT NOT NULL DEFAULT '',
            decided_on TEXT,
            comment TEXT NOT NULL DEFAULT '',
            UNIQUE (chain_id, position)
        );
        CREATE INDEX document_approval_steps_idx
            ON document_approval_steps (chain_id, position);
        CREATE INDEX document_approval_pending_idx
            ON document_approval_steps (status, due_on, assignee);
        """,
    ),
    (
        74,
        "archive restore drills",
        """
        CREATE TABLE archive_restore_drills (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            batch_id INTEGER NOT NULL REFERENCES archive_batches(id),
            scope TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'scheduled'
                CHECK (status IN ('scheduled', 'passed', 'failed', 'cancelled')),
            scheduled_on TEXT NOT NULL,
            due_on TEXT NOT NULL,
            scheduled_by TEXT NOT NULL,
            performed_by TEXT NOT NULL DEFAULT '',
            performed_on TEXT,
            duration_minutes INTEGER CHECK (duration_minutes > 0),
            records_checked INTEGER CHECK (records_checked >= 0),
            checksum_verified INTEGER CHECK (checksum_verified IN (0, 1)),
            failures INTEGER CHECK (failures >= 0),
            failure_detail TEXT NOT NULL DEFAULT '',
            note TEXT NOT NULL DEFAULT '',
            CHECK (due_on >= scheduled_on),
            CHECK (performed_on IS NULL OR performed_on >= scheduled_on)
        );
        CREATE INDEX archive_drills_batch_idx
            ON archive_restore_drills (batch_id, status, due_on);
        CREATE INDEX archive_drills_due_idx
            ON archive_restore_drills (status, due_on);
        """,
    ),
    (
        75,
        "uncertainty Monte Carlo cross-checks",
        """
        CREATE TABLE uncertainty_cross_checks (
            id INTEGER PRIMARY KEY,
            template_id INTEGER NOT NULL REFERENCES budget_templates(id),
            run_on TEXT NOT NULL,
            run_by TEXT NOT NULL,
            trials INTEGER NOT NULL CHECK (trials >= 1000),
            seed INTEGER NOT NULL,
            component_count INTEGER NOT NULL CHECK (component_count >= 1),
            tolerance_pct TEXT NOT NULL,
            analytic_combined TEXT NOT NULL,
            monte_carlo_sd TEXT NOT NULL,
            monte_carlo_mean TEXT NOT NULL,
            coverage_low TEXT NOT NULL,
            coverage_high TEXT NOT NULL,
            divergence_pct TEXT NOT NULL,
            divergent INTEGER NOT NULL CHECK (divergent IN (0, 1))
        );
        CREATE INDEX uncertainty_cross_checks_idx
            ON uncertainty_cross_checks (template_id, run_on, id);
        CREATE INDEX uncertainty_cross_checks_divergent_idx
            ON uncertainty_cross_checks (divergent, run_on);
        """,
    ),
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
