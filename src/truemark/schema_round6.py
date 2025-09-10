"""Round-6 migrations (versions 56+).

Appended after schema_latest; schema.py concatenates the tuples
in version order. New migrations are appended here, never edited
after release.
"""

ROUND6_MIGRATIONS: tuple[tuple[int, str, str], ...] = (
    (
        56,
        "uncertainty budget templates",
        """
        CREATE TABLE budget_templates (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            parameter TEXT NOT NULL,
            unit TEXT NOT NULL,
            range_low TEXT NOT NULL,
            range_high TEXT NOT NULL,
            coverage_factor TEXT NOT NULL DEFAULT '2',
            status TEXT NOT NULL DEFAULT 'draft'
                CHECK (status IN ('draft', 'approved', 'retired')),
            created_by TEXT NOT NULL,
            approved_by TEXT NOT NULL DEFAULT '',
            approved_on TEXT,
            note TEXT NOT NULL DEFAULT '',
            CHECK (CAST(range_high AS REAL) > CAST(range_low AS REAL))
        );
        CREATE INDEX budget_templates_parameter_idx
            ON budget_templates (parameter, status);
        CREATE TABLE budget_template_components (
            id INTEGER PRIMARY KEY,
            template_id INTEGER NOT NULL REFERENCES budget_templates(id),
            name TEXT NOT NULL,
            kind TEXT NOT NULL CHECK (kind IN ('type_a', 'type_b')),
            distribution TEXT NOT NULL
                CHECK (distribution IN ('normal', 'rectangular', 'triangular', 'u_shaped')),
            estimate TEXT NOT NULL,
            sensitivity TEXT NOT NULL DEFAULT '1',
            degrees_of_freedom INTEGER CHECK (degrees_of_freedom >= 1),
            source TEXT NOT NULL DEFAULT '',
            UNIQUE (template_id, name)
        );
        CREATE TABLE budget_template_applications (
            id INTEGER PRIMARY KEY,
            template_id INTEGER NOT NULL REFERENCES budget_templates(id),
            procedure_id INTEGER NOT NULL REFERENCES procedures(id),
            applied_on TEXT NOT NULL,
            applied_by TEXT NOT NULL,
            components_copied INTEGER NOT NULL CHECK (components_copied >= 0),
            replaced_existing INTEGER NOT NULL DEFAULT 0
                CHECK (replaced_existing IN (0, 1))
        );
        CREATE INDEX budget_template_applications_idx
            ON budget_template_applications (procedure_id, applied_on);
        """,
    ),
    (
        57,
        "job data review second-person check",
        """
        CREATE TABLE job_data_reviews (
            id INTEGER PRIMARY KEY,
            job_id INTEGER NOT NULL REFERENCES calibration_jobs(id),
            submitted_by TEXT NOT NULL,
            submitted_on TEXT NOT NULL,
            reviewer TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending'
                CHECK (status IN
                    ('pending', 'approved', 'rejected', 'changes_requested')),
            decided_by TEXT NOT NULL DEFAULT '',
            decided_on TEXT,
            note TEXT NOT NULL DEFAULT '',
            decision_note TEXT NOT NULL DEFAULT '',
            CHECK (reviewer <> submitted_by),
            CHECK (decided_on IS NULL OR decided_on >= submitted_on)
        );
        CREATE INDEX job_data_reviews_job_idx
            ON job_data_reviews (job_id, id);
        CREATE INDEX job_data_reviews_queue_idx
            ON job_data_reviews (status, reviewer, submitted_on);
        CREATE TABLE data_review_findings (
            id INTEGER PRIMARY KEY,
            review_id INTEGER NOT NULL REFERENCES job_data_reviews(id),
            category TEXT NOT NULL
                CHECK (category IN
                    ('points', 'uncertainty', 'standard', 'documentation', 'other')),
            severity TEXT NOT NULL CHECK (severity IN ('minor', 'major')),
            detail TEXT NOT NULL,
            raised_by TEXT NOT NULL,
            raised_on TEXT NOT NULL,
            resolved_by TEXT NOT NULL DEFAULT '',
            resolved_on TEXT,
            resolution TEXT NOT NULL DEFAULT ''
        );
        CREATE INDEX data_review_findings_review_idx
            ON data_review_findings (review_id, severity, resolved_on);
        """,
    ),
    (
        58,
        "out-of-tolerance impact cases",
        """
        CREATE TABLE oot_cases (
            id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE,
            job_id INTEGER NOT NULL REFERENCES calibration_jobs(id),
            instrument_id INTEGER NOT NULL REFERENCES instruments(id),
            status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'closed')),
            severity TEXT NOT NULL CHECK (severity IN ('marginal', 'major', 'critical')),
            worst_ratio TEXT NOT NULL, failed_points INTEGER NOT NULL CHECK (failed_points >= 1),
            window_start TEXT NOT NULL, opened_by TEXT NOT NULL, opened_on TEXT NOT NULL,
            decision TEXT NOT NULL DEFAULT '' CHECK (decision IN
                ('', 'no_impact', 'notify_customer', 'recall_certificates', 'repeat_calibration')),
            decided_by TEXT NOT NULL DEFAULT '', decided_on TEXT,
            decision_note TEXT NOT NULL DEFAULT '', notified_by TEXT NOT NULL DEFAULT '',
            notified_on TEXT, notify_channel TEXT NOT NULL DEFAULT '' CHECK (notify_channel IN
                ('', 'email', 'phone', 'letter', 'portal', 'in_person')),
            nonconformance_id INTEGER REFERENCES nonconformances(id),
            closed_by TEXT NOT NULL DEFAULT '', closed_on TEXT,
            closure_note TEXT NOT NULL DEFAULT '',
            CHECK (decided_on IS NULL OR decided_on >= opened_on),
            CHECK (closed_on IS NULL OR closed_on >= opened_on)
        );
        CREATE INDEX oot_cases_job_idx ON oot_cases (job_id, status);
        CREATE INDEX oot_cases_queue_idx ON oot_cases (status, severity, opened_on);
        CREATE TABLE oot_assessments (
            id INTEGER PRIMARY KEY, case_id INTEGER NOT NULL REFERENCES oot_cases(id),
            assessed_by TEXT NOT NULL, assessed_on TEXT NOT NULL,
            window_start TEXT NOT NULL, window_end TEXT NOT NULL,
            certificates_affected INTEGER NOT NULL CHECK (certificates_affected >= 0),
            jobs_affected INTEGER NOT NULL CHECK (jobs_affected >= 0),
            customers_affected INTEGER NOT NULL CHECK (customers_affected >= 0),
            note TEXT NOT NULL DEFAULT ''
        );
        CREATE INDEX oot_assessments_case_idx ON oot_assessments (case_id, id);
        CREATE TABLE oot_actions (
            id INTEGER PRIMARY KEY, case_id INTEGER NOT NULL REFERENCES oot_cases(id),
            title TEXT NOT NULL, owner TEXT NOT NULL, due_on TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'done', 'cancelled')),
            created_by TEXT NOT NULL, created_on TEXT NOT NULL,
            completed_by TEXT NOT NULL DEFAULT '', completed_on TEXT,
            completion_note TEXT NOT NULL DEFAULT '',
            CHECK (completed_on IS NULL OR completed_on >= created_on)
        );
        CREATE INDEX oot_actions_case_idx ON oot_actions (case_id, status, due_on);
        CREATE INDEX oot_actions_due_idx ON oot_actions (status, due_on, owner);
        """,
    ),
    (
        59,
        "intermediate checks and environmental alarms",
        """
        CREATE TABLE check_plans (
            id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE,
            standard_id INTEGER REFERENCES reference_standards(id),
            asset_id INTEGER REFERENCES equipment_assets(id),
            interval_days INTEGER NOT NULL CHECK (interval_days >= 1),
            acceptance_limit TEXT NOT NULL CHECK (CAST(acceptance_limit AS REAL) > 0),
            unit TEXT NOT NULL, method TEXT NOT NULL, starts_on TEXT NOT NULL,
            active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
            created_by TEXT NOT NULL, note TEXT NOT NULL DEFAULT '',
            CHECK ((standard_id IS NULL) <> (asset_id IS NULL))
        );
        CREATE INDEX check_plans_target_idx ON check_plans (standard_id, asset_id, active);
        CREATE TABLE check_results (
            id INTEGER PRIMARY KEY, plan_id INTEGER NOT NULL REFERENCES check_plans(id),
            performed_on TEXT NOT NULL, performed_by TEXT NOT NULL,
            measured TEXT NOT NULL, expected TEXT NOT NULL, deviation TEXT NOT NULL,
            outcome TEXT NOT NULL CHECK (outcome IN ('pass', 'fail')),
            note TEXT NOT NULL DEFAULT ''
        );
        CREATE INDEX check_results_plan_idx ON check_results (plan_id, performed_on, id);
        CREATE TABLE check_quarantines (
            id INTEGER PRIMARY KEY, plan_id INTEGER NOT NULL REFERENCES check_plans(id),
            result_id INTEGER NOT NULL REFERENCES check_results(id),
            standard_id INTEGER REFERENCES reference_standards(id),
            asset_id INTEGER REFERENCES equipment_assets(id),
            status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'released')),
            opened_on TEXT NOT NULL, opened_by TEXT NOT NULL,
            released_on TEXT, released_by TEXT NOT NULL DEFAULT '',
            release_result_id INTEGER REFERENCES check_results(id),
            note TEXT NOT NULL DEFAULT '',
            CHECK ((standard_id IS NULL) <> (asset_id IS NULL)),
            CHECK (released_on IS NULL OR released_on >= opened_on)
        );
        CREATE INDEX check_quarantines_open_idx
            ON check_quarantines (status, standard_id, asset_id);
        CREATE TABLE env_alarm_rules (
            id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE, location TEXT NOT NULL,
            temp_min_c TEXT, temp_max_c TEXT, humidity_min_pct TEXT, humidity_max_pct TEXT,
            severity TEXT NOT NULL DEFAULT 'warning'
                CHECK (severity IN ('warning', 'critical')),
            sustained_count INTEGER NOT NULL DEFAULT 1 CHECK (sustained_count >= 1),
            active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
            created_by TEXT NOT NULL, note TEXT NOT NULL DEFAULT '',
            CHECK (temp_min_c IS NOT NULL OR temp_max_c IS NOT NULL
                OR humidity_min_pct IS NOT NULL OR humidity_max_pct IS NOT NULL),
            CHECK (temp_min_c IS NULL OR temp_max_c IS NULL
                OR CAST(temp_min_c AS REAL) <= CAST(temp_max_c AS REAL)),
            CHECK (humidity_min_pct IS NULL OR humidity_max_pct IS NULL
                OR CAST(humidity_min_pct AS REAL) <= CAST(humidity_max_pct AS REAL))
        );
        CREATE INDEX env_alarm_rules_location_idx ON env_alarm_rules (location, active);
        CREATE TABLE env_alarm_events (
            id INTEGER PRIMARY KEY, rule_id INTEGER NOT NULL REFERENCES env_alarm_rules(id),
            location TEXT NOT NULL, severity TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'open'
                CHECK (status IN ('open', 'acknowledged', 'resolved')),
            opened_on TEXT NOT NULL,
            opened_reading_id INTEGER NOT NULL REFERENCES environment_readings(id),
            breach_count INTEGER NOT NULL CHECK (breach_count >= 1),
            detail TEXT NOT NULL DEFAULT '',
            acknowledged_by TEXT NOT NULL DEFAULT '', acknowledged_on TEXT,
            resolved_by TEXT NOT NULL DEFAULT '', resolved_on TEXT,
            resolution TEXT NOT NULL DEFAULT '' CHECK (resolution IN ('', 'auto', 'manual')),
            note TEXT NOT NULL DEFAULT '',
            CHECK (resolved_on IS NULL OR resolved_on >= opened_on)
        );
        CREATE UNIQUE INDEX env_alarm_events_live_idx
            ON env_alarm_events (rule_id, location) WHERE status IN ('open', 'acknowledged');
        CREATE INDEX env_alarm_events_queue_idx ON env_alarm_events (status, severity, opened_on);
        """,
    ),
    (
        60,
        "tax jurisdictions and determinations",
        """
        CREATE TABLE tax_jurisdictions (
            id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE, name TEXT NOT NULL,
            active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
            created_by TEXT NOT NULL, note TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE tax_rate_periods (
            id INTEGER PRIMARY KEY,
            jurisdiction_id INTEGER NOT NULL REFERENCES tax_jurisdictions(id),
            kind TEXT NOT NULL CHECK (kind IN ('standard', 'reduced', 'zero', 'exempt')),
            rate_pct TEXT NOT NULL CHECK (CAST(rate_pct AS REAL) BETWEEN 0 AND 100),
            effective_from TEXT NOT NULL, effective_to TEXT,
            created_by TEXT NOT NULL, note TEXT NOT NULL DEFAULT '',
            CHECK (effective_to IS NULL OR effective_to >= effective_from),
            CHECK (kind NOT IN ('zero', 'exempt') OR CAST(rate_pct AS REAL) = 0)
        );
        CREATE INDEX tax_rate_periods_lookup_idx
            ON tax_rate_periods (jurisdiction_id, kind, effective_from);
        CREATE TABLE customer_tax_profiles (
            id INTEGER PRIMARY KEY,
            customer_id INTEGER NOT NULL UNIQUE REFERENCES customers(id),
            jurisdiction_id INTEGER NOT NULL REFERENCES tax_jurisdictions(id),
            rate_kind TEXT NOT NULL DEFAULT 'standard'
                CHECK (rate_kind IN ('standard', 'reduced', 'zero', 'exempt')),
            exemption_ref TEXT NOT NULL DEFAULT '', exemption_expires_on TEXT,
            updated_by TEXT NOT NULL, note TEXT NOT NULL DEFAULT '',
            CHECK (exemption_expires_on IS NULL OR exemption_ref <> '')
        );
        CREATE TABLE invoice_tax_determinations (
            id INTEGER PRIMARY KEY,
            invoice_id INTEGER NOT NULL UNIQUE REFERENCES invoices(id),
            customer_id INTEGER NOT NULL REFERENCES customers(id),
            jurisdiction_id INTEGER REFERENCES tax_jurisdictions(id),
            jurisdiction_code TEXT NOT NULL DEFAULT '',
            kind TEXT NOT NULL, source TEXT NOT NULL
                CHECK (source IN ('jurisdiction', 'exemption', 'lab_default')),
            rate_pct TEXT NOT NULL, subtotal_cents INTEGER NOT NULL,
            tax_cents INTEGER NOT NULL, determined_on TEXT NOT NULL,
            exemption_expired INTEGER NOT NULL DEFAULT 0
                CHECK (exemption_expired IN (0, 1)),
            reason TEXT NOT NULL DEFAULT ''
        );
        CREATE INDEX invoice_tax_det_report_idx
            ON invoice_tax_determinations (jurisdiction_code, determined_on);
        """,
    ),
    (
        61,
        "capacity simulation scenarios and runs",
        """
        CREATE TABLE capacity_scenarios (
            id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE,
            starts_on TEXT NOT NULL,
            horizon_weeks INTEGER NOT NULL CHECK (horizon_weeks BETWEEN 1 AND 52),
            demand_multiplier TEXT NOT NULL
                CHECK (CAST(demand_multiplier AS REAL) > 0),
            extra_technicians INTEGER NOT NULL DEFAULT 0
                CHECK (extra_technicians >= 0),
            extra_minutes_per_week INTEGER NOT NULL DEFAULT 0
                CHECK (extra_minutes_per_week >= 0),
            overtime_pct TEXT NOT NULL DEFAULT '0'
                CHECK (CAST(overtime_pct AS REAL) BETWEEN 0 AND 100),
            demand_source TEXT NOT NULL CHECK (demand_source IN ('forecast', 'open_jobs')),
            forecast_id INTEGER REFERENCES demand_forecasts(id),
            created_by TEXT NOT NULL, note TEXT NOT NULL DEFAULT '',
            CHECK ((demand_source = 'forecast') = (forecast_id IS NOT NULL))
        );
        CREATE TABLE capacity_runs (
            id INTEGER PRIMARY KEY,
            scenario_id INTEGER NOT NULL REFERENCES capacity_scenarios(id),
            run_on TEXT NOT NULL, run_by TEXT NOT NULL,
            demand_multiplier TEXT NOT NULL,
            total_demand_minutes INTEGER NOT NULL,
            total_available_minutes INTEGER NOT NULL,
            final_backlog_minutes INTEGER NOT NULL,
            breach_weeks INTEGER NOT NULL, peak_utilisation_pct TEXT NOT NULL,
            required_extra_fte TEXT NOT NULL
        );
        CREATE INDEX capacity_runs_scenario_idx ON capacity_runs (scenario_id, id);
        CREATE TABLE capacity_run_weeks (
            id INTEGER PRIMARY KEY,
            run_id INTEGER NOT NULL REFERENCES capacity_runs(id),
            week_start TEXT NOT NULL, demand_minutes INTEGER NOT NULL,
            available_minutes INTEGER NOT NULL, backlog_minutes INTEGER NOT NULL,
            utilisation_pct TEXT, breach INTEGER NOT NULL CHECK (breach IN (0, 1)),
            UNIQUE (run_id, week_start)
        );
        """,
    ),
    (
        62,
        "audit trail export batches",
        """
        CREATE TABLE audit_export_batches (
            id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE,
            filter_json TEXT NOT NULL DEFAULT '{}',
            entry_count INTEGER NOT NULL CHECK (entry_count >= 0),
            first_entry_id INTEGER, last_entry_id INTEGER,
            chain_head TEXT NOT NULL, signed INTEGER NOT NULL DEFAULT 0
                CHECK (signed IN (0, 1)),
            status TEXT NOT NULL DEFAULT 'exported'
                CHECK (status IN ('exported', 'verified', 'failed')),
            output_name TEXT NOT NULL DEFAULT '',
            created_by TEXT NOT NULL, created_at TEXT NOT NULL,
            verified_by TEXT NOT NULL DEFAULT '', verified_at TEXT,
            CHECK ((entry_count = 0) = (first_entry_id IS NULL)),
            CHECK ((entry_count = 0) = (last_entry_id IS NULL)),
            CHECK (first_entry_id IS NULL OR last_entry_id >= first_entry_id)
        );
        CREATE INDEX audit_export_batches_status_idx
            ON audit_export_batches (status, id);
        """,
    ),
    (
        63,
        "consumables inventory and customer asset register",
        """
        CREATE TABLE consumable_items (
            id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL, unit TEXT NOT NULL,
            reorder_level INTEGER NOT NULL DEFAULT 0 CHECK (reorder_level >= 0),
            branch_id INTEGER REFERENCES branches(id),
            active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
            created_by TEXT NOT NULL, note TEXT NOT NULL DEFAULT ''
        );
        CREATE INDEX consumable_items_branch_idx
            ON consumable_items (branch_id, active, code);
        CREATE TABLE consumable_movements (
            id INTEGER PRIMARY KEY,
            item_id INTEGER NOT NULL REFERENCES consumable_items(id),
            kind TEXT NOT NULL CHECK (kind IN ('receive', 'issue', 'adjust', 'expire')),
            quantity INTEGER NOT NULL CHECK (quantity <> 0),
            unit_cost_cents INTEGER CHECK (unit_cost_cents >= 0),
            reason TEXT NOT NULL DEFAULT '', actor TEXT NOT NULL,
            occurred_on TEXT NOT NULL,
            job_id INTEGER REFERENCES calibration_jobs(id),
            expires_on TEXT,
            CHECK (kind <> 'receive' OR quantity > 0),
            CHECK (kind NOT IN ('issue', 'expire') OR quantity < 0),
            CHECK (expires_on IS NULL OR kind = 'receive'),
            CHECK (expires_on IS NULL OR expires_on >= occurred_on)
        );
        CREATE INDEX consumable_movements_item_idx
            ON consumable_movements (item_id, occurred_on, id);
        CREATE INDEX consumable_movements_job_idx
            ON consumable_movements (job_id, item_id);
        CREATE TABLE customer_asset_snapshots (
            id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE,
            customer_id INTEGER NOT NULL REFERENCES customers(id),
            declared_on TEXT NOT NULL,
            source TEXT NOT NULL DEFAULT 'recorded'
                CHECK (source IN ('recorded', 'imported')),
            recorded_by TEXT NOT NULL, note TEXT NOT NULL DEFAULT ''
        );
        CREATE INDEX customer_asset_snapshots_customer_idx
            ON customer_asset_snapshots (customer_id, declared_on, id);
        CREATE TABLE customer_declared_assets (
            id INTEGER PRIMARY KEY,
            snapshot_id INTEGER NOT NULL REFERENCES customer_asset_snapshots(id),
            serial TEXT NOT NULL, instrument_type TEXT NOT NULL DEFAULT '',
            description TEXT NOT NULL DEFAULT '',
            UNIQUE (snapshot_id, serial)
        );
        CREATE TABLE asset_discrepancy_resolutions (
            id INTEGER PRIMARY KEY,
            snapshot_id INTEGER NOT NULL REFERENCES customer_asset_snapshots(id),
            serial TEXT NOT NULL,
            kind TEXT NOT NULL CHECK (kind IN ('missing_in_lab', 'unknown_declared')),
            resolution TEXT NOT NULL, resolved_by TEXT NOT NULL,
            resolved_on TEXT NOT NULL,
            UNIQUE (snapshot_id, serial, kind)
        );
        CREATE INDEX asset_discrepancy_resolutions_idx
            ON asset_discrepancy_resolutions (snapshot_id, kind, serial);
        """,
    ),
)
