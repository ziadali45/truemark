"""Round-9 migrations (versions 85+).

Replicate readings sit apart from the measurement point row: the
point keeps the single as-found/as-left values the certificate is
decided on, while replicates are the repeated readings behind a
statistical review. Outlier reviews snapshot the statistic and
critical value at review time, so a later replicate cannot
rewrite why a job was held.
"""

ROUND9_MIGRATIONS: tuple[tuple[int, str, str], ...] = (
    (
        85,
        "measurement replicates and outlier reviews",
        """
        CREATE TABLE measurement_replicates (
            id INTEGER PRIMARY KEY,
            point_id INTEGER NOT NULL REFERENCES measurement_points(id),
            phase TEXT NOT NULL CHECK (phase IN ('as_found', 'as_left')),
            value TEXT NOT NULL,
            recorded_by TEXT NOT NULL,
            recorded_on TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT ''
        );
        CREATE INDEX measurement_replicates_point_idx
            ON measurement_replicates (point_id, phase, id);
        CREATE TABLE outlier_reviews (
            id INTEGER PRIMARY KEY,
            job_id INTEGER NOT NULL REFERENCES calibration_jobs(id),
            point_id INTEGER NOT NULL REFERENCES measurement_points(id),
            phase TEXT NOT NULL CHECK (phase IN ('as_found', 'as_left')),
            method TEXT NOT NULL CHECK (method IN ('grubbs', 'dixon')),
            sample_size INTEGER NOT NULL CHECK (sample_size >= 3),
            suspect_value TEXT NOT NULL,
            statistic TEXT NOT NULL,
            critical_value TEXT NOT NULL,
            status TEXT NOT NULL
                CHECK (status IN ('clear', 'flagged', 'held', 'released', 'confirmed')),
            reviewed_by TEXT NOT NULL,
            reviewed_on TEXT NOT NULL,
            decided_by TEXT NOT NULL DEFAULT '',
            decided_on TEXT,
            decision_note TEXT NOT NULL DEFAULT '',
            CHECK (decided_on IS NULL OR decided_on >= reviewed_on),
            CHECK ((status IN ('released', 'confirmed')) = (decided_on IS NOT NULL))
        );
        CREATE UNIQUE INDEX outlier_reviews_open_idx
            ON outlier_reviews (point_id, phase, method)
            WHERE status IN ('flagged', 'held');
        CREATE INDEX outlier_reviews_job_idx
            ON outlier_reviews (job_id, status, id);
        CREATE INDEX outlier_reviews_point_idx
            ON outlier_reviews (point_id, phase, id);
        """,
    ),
    (
        86,
        "sla breach forecast snapshots",
        """
        CREATE TABLE sla_forecast_runs (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            as_of TEXT NOT NULL,
            recorded_by TEXT NOT NULL,
            open_jobs INTEGER NOT NULL CHECK (open_jobs >= 0),
            critical_jobs INTEGER NOT NULL CHECK (critical_jobs >= 0),
            note TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE sla_forecast_lines (
            id INTEGER PRIMARY KEY,
            run_id INTEGER NOT NULL REFERENCES sla_forecast_runs(id),
            job_id INTEGER NOT NULL REFERENCES calibration_jobs(id),
            customer_code TEXT NOT NULL,
            promised_on TEXT,
            projected_on TEXT NOT NULL,
            projected_p90_on TEXT NOT NULL,
            risk TEXT NOT NULL
                CHECK (risk IN ('breached', 'critical', 'watch',
                                'comfortable', 'unpromised')),
            queue_position INTEGER NOT NULL CHECK (queue_position >= 1),
            expected_days INTEGER NOT NULL CHECK (expected_days >= 0),
            UNIQUE (run_id, job_id)
        );
        CREATE INDEX sla_forecast_lines_run_idx
            ON sla_forecast_lines (run_id, risk, projected_on);
        CREATE INDEX sla_forecast_lines_job_idx
            ON sla_forecast_lines (job_id, run_id);
        """,
    ),
    (
        87,
        "technician workload rebalance moves",
        """
        CREATE TABLE rebalance_moves (
            id INTEGER PRIMARY KEY,
            job_id INTEGER NOT NULL REFERENCES calibration_jobs(id),
            from_technician_id INTEGER REFERENCES technicians(id),
            to_technician_id INTEGER NOT NULL REFERENCES technicians(id),
            moved_by TEXT NOT NULL,
            moved_on TEXT NOT NULL,
            reason TEXT NOT NULL,
            estimated_minutes INTEGER NOT NULL CHECK (estimated_minutes >= 0),
            source_backlog_minutes INTEGER NOT NULL
                CHECK (source_backlog_minutes >= 0),
            target_backlog_minutes INTEGER NOT NULL
                CHECK (target_backlog_minutes >= 0),
            override_guard INTEGER NOT NULL DEFAULT 0
                CHECK (override_guard IN (0, 1)),
            CHECK (from_technician_id IS NULL
                   OR from_technician_id <> to_technician_id)
        );
        CREATE INDEX rebalance_moves_job_idx
            ON rebalance_moves (job_id, moved_on, id);
        CREATE INDEX rebalance_moves_target_idx
            ON rebalance_moves (to_technician_id, moved_on, id);
        """,
    ),
    (
        88,
        "equipment replacement plans",
        """
        CREATE TABLE replacement_plans (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            asset_id INTEGER NOT NULL REFERENCES equipment_assets(id),
            planned_on TEXT NOT NULL,
            budget_cents INTEGER NOT NULL CHECK (budget_cents >= 0),
            score_at_plan INTEGER NOT NULL
                CHECK (score_at_plan BETWEEN 0 AND 100),
            status TEXT NOT NULL DEFAULT 'planned'
                CHECK (status IN ('planned', 'approved', 'deferred',
                                  'completed', 'cancelled')),
            created_by TEXT NOT NULL,
            created_on TEXT NOT NULL,
            decided_by TEXT NOT NULL DEFAULT '',
            decided_on TEXT,
            note TEXT NOT NULL DEFAULT '',
            CHECK (planned_on >= created_on),
            CHECK (decided_on IS NULL OR decided_on >= created_on)
        );
        CREATE UNIQUE INDEX replacement_plans_open_idx
            ON replacement_plans (asset_id)
            WHERE status IN ('planned', 'approved');
        CREATE INDEX replacement_plans_due_idx
            ON replacement_plans (status, planned_on, id);
        """,
    ),
    (
        89,
        "audit finding recurrence escalations",
        """
        CREATE TABLE finding_escalations (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            clause TEXT NOT NULL,
            clause_key TEXT NOT NULL,
            level TEXT NOT NULL
                CHECK (level IN ('watch', 'escalate', 'critical')),
            occurrences INTEGER NOT NULL CHECK (occurrences >= 2),
            audits_spanned INTEGER NOT NULL CHECK (audits_spanned >= 1),
            repeat_after_closure INTEGER NOT NULL DEFAULT 0
                CHECK (repeat_after_closure IN (0, 1)),
            status TEXT NOT NULL DEFAULT 'open'
                CHECK (status IN ('open', 'acknowledged', 'closed')),
            raised_by TEXT NOT NULL,
            raised_on TEXT NOT NULL,
            acknowledged_by TEXT NOT NULL DEFAULT '',
            acknowledged_on TEXT,
            closed_by TEXT NOT NULL DEFAULT '',
            closed_on TEXT,
            note TEXT NOT NULL DEFAULT '',
            CHECK (acknowledged_on IS NULL OR acknowledged_on >= raised_on),
            CHECK (closed_on IS NULL OR closed_on >= raised_on)
        );
        CREATE UNIQUE INDEX finding_escalations_open_idx
            ON finding_escalations (clause_key)
            WHERE status IN ('open', 'acknowledged');
        CREATE INDEX finding_escalations_status_idx
            ON finding_escalations (status, raised_on, id);
        """,
    ),
    (
        90,
        "retention disposition executions",
        """
        CREATE TABLE disposition_executions (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            record_type TEXT NOT NULL,
            method TEXT NOT NULL
                CHECK (method IN ('archive', 'destroy', 'return')),
            as_of TEXT NOT NULL,
            retention_years INTEGER NOT NULL
                CHECK (retention_years BETWEEN 1 AND 50),
            executed_count INTEGER NOT NULL DEFAULT 0
                CHECK (executed_count >= 0),
            held_skipped INTEGER NOT NULL DEFAULT 0
                CHECK (held_skipped >= 0),
            executed_by TEXT NOT NULL,
            executed_on TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            CHECK (executed_on >= as_of)
        );
        CREATE TABLE disposition_lines (
            id INTEGER PRIMARY KEY,
            execution_id INTEGER NOT NULL
                REFERENCES disposition_executions(id),
            record_type TEXT NOT NULL,
            record_id INTEGER NOT NULL,
            record_date TEXT NOT NULL,
            UNIQUE (record_type, record_id)
        );
        CREATE INDEX disposition_lines_execution_idx
            ON disposition_lines (execution_id, record_date, id);
        CREATE INDEX disposition_executions_type_idx
            ON disposition_executions (record_type, executed_on, id);
        """,
    ),
    (
        91,
        "invoice disputes",
        """
        CREATE TABLE invoice_disputes (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            invoice_id INTEGER NOT NULL REFERENCES invoices(id),
            category TEXT NOT NULL
                CHECK (category IN ('price', 'quality', 'quantity',
                                    'tax', 'other')),
            disputed_cents INTEGER NOT NULL CHECK (disputed_cents > 0),
            status TEXT NOT NULL DEFAULT 'open'
                CHECK (status IN ('open', 'responded', 'resolved',
                                  'rejected', 'withdrawn')),
            reason TEXT NOT NULL,
            opened_by TEXT NOT NULL,
            opened_on TEXT NOT NULL,
            response TEXT NOT NULL DEFAULT '',
            responded_by TEXT NOT NULL DEFAULT '',
            responded_on TEXT,
            resolution TEXT NOT NULL DEFAULT ''
                CHECK (resolution IN ('', 'credit', 'rebill',
                                      'no_action')),
            resolved_by TEXT NOT NULL DEFAULT '',
            resolved_on TEXT,
            credit_note_id INTEGER REFERENCES credit_notes(id),
            CHECK (responded_on IS NULL OR responded_on >= opened_on),
            CHECK (resolved_on IS NULL OR resolved_on >= opened_on),
            CHECK ((resolution = 'credit') = (credit_note_id IS NOT NULL))
        );
        CREATE INDEX invoice_disputes_invoice_idx
            ON invoice_disputes (invoice_id, status, id);
        CREATE INDEX invoice_disputes_open_idx
            ON invoice_disputes (status, opened_on, id);
        """,
    ),
    (
        92,
        "inter-branch transfer pricing rules and charges",
        """
        CREATE TABLE transfer_price_rules (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            from_branch_id INTEGER NOT NULL REFERENCES branches(id),
            to_branch_id INTEGER NOT NULL REFERENCES branches(id),
            service_kind TEXT NOT NULL
                CHECK (service_kind IN ('calibration', 'repair',
                                        'consulting', 'expedited')),
            markup_bps INTEGER NOT NULL
                CHECK (markup_bps BETWEEN 0 AND 10000),
            fixed_fee_cents INTEGER NOT NULL DEFAULT 0
                CHECK (fixed_fee_cents >= 0),
            effective_on TEXT NOT NULL,
            expires_on TEXT,
            active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
            created_by TEXT NOT NULL,
            created_on TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            CHECK (from_branch_id <> to_branch_id),
            CHECK (expires_on IS NULL OR expires_on >= effective_on)
        );
        CREATE INDEX transfer_price_rules_route_idx
            ON transfer_price_rules
               (from_branch_id, to_branch_id, service_kind, active);
        CREATE TABLE transfer_charges (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            rule_id INTEGER NOT NULL REFERENCES transfer_price_rules(id),
            job_id INTEGER REFERENCES calibration_jobs(id),
            from_branch_id INTEGER NOT NULL REFERENCES branches(id),
            to_branch_id INTEGER NOT NULL REFERENCES branches(id),
            service_kind TEXT NOT NULL,
            base_cents INTEGER NOT NULL CHECK (base_cents >= 0),
            markup_cents INTEGER NOT NULL CHECK (markup_cents >= 0),
            fee_cents INTEGER NOT NULL CHECK (fee_cents >= 0),
            total_cents INTEGER NOT NULL CHECK (total_cents >= 0),
            status TEXT NOT NULL DEFAULT 'issued'
                CHECK (status IN ('issued', 'settled', 'waived')),
            charged_on TEXT NOT NULL,
            settled_by TEXT NOT NULL DEFAULT '',
            settled_on TEXT,
            note TEXT NOT NULL DEFAULT '',
            CHECK (total_cents = base_cents + markup_cents + fee_cents),
            CHECK (settled_on IS NULL OR settled_on >= charged_on),
            CHECK ((status = 'issued') = (settled_on IS NULL))
        );
        CREATE UNIQUE INDEX transfer_charges_job_idx
            ON transfer_charges (job_id)
            WHERE job_id IS NOT NULL AND status <> 'waived';
        CREATE INDEX transfer_charges_route_idx
            ON transfer_charges (from_branch_id, to_branch_id, status, charged_on);
        """,
    ),
    (
        93,
        "method uncertainty validation studies",
        """
        CREATE TABLE uncertainty_studies (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            title TEXT NOT NULL,
            method_ref TEXT NOT NULL,
            procedure_id INTEGER REFERENCES procedures(id),
            measurand TEXT NOT NULL,
            unit TEXT NOT NULL,
            target_uncertainty TEXT NOT NULL,
            max_bias TEXT NOT NULL,
            max_rsd_pct TEXT NOT NULL,
            min_observations INTEGER NOT NULL
                CHECK (min_observations BETWEEN 3 AND 200),
            status TEXT NOT NULL DEFAULT 'planned'
                CHECK (status IN ('planned', 'collecting', 'in_review',
                                  'approved', 'rejected')),
            owner TEXT NOT NULL,
            planned_on TEXT NOT NULL,
            due_on TEXT,
            submitted_by TEXT NOT NULL DEFAULT '',
            submitted_on TEXT,
            signed_by TEXT NOT NULL DEFAULT '',
            signed_on TEXT,
            conclusion TEXT NOT NULL DEFAULT '',
            CHECK (due_on IS NULL OR due_on >= planned_on),
            CHECK (submitted_on IS NULL OR submitted_on >= planned_on),
            CHECK (signed_on IS NULL OR signed_on >= planned_on),
            CHECK ((status IN ('approved', 'rejected'))
                   = (signed_on IS NOT NULL))
        );
        CREATE INDEX uncertainty_studies_status_idx
            ON uncertainty_studies (status, due_on, code);
        CREATE TABLE uncertainty_observations (
            id INTEGER PRIMARY KEY,
            study_id INTEGER NOT NULL REFERENCES uncertainty_studies(id),
            label TEXT NOT NULL,
            observed_uncertainty TEXT NOT NULL,
            bias TEXT NOT NULL,
            recorded_by TEXT NOT NULL,
            recorded_on TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            UNIQUE (study_id, label)
        );
        CREATE INDEX uncertainty_observations_study_idx
            ON uncertainty_observations (study_id, recorded_on, id);
        """,
    ),
    (
        94,
        "backup verification schedules and drill results",
        """
        CREATE TABLE backup_verification_schedules (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            label TEXT NOT NULL,
            location TEXT NOT NULL,
            cadence_days INTEGER NOT NULL
                CHECK (cadence_days BETWEEN 1 AND 365),
            owner TEXT NOT NULL,
            starts_on TEXT NOT NULL,
            active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
            created_by TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT ''
        );
        CREATE INDEX backup_verification_schedules_active_idx
            ON backup_verification_schedules (active, starts_on, code);
        CREATE TABLE backup_drill_results (
            id INTEGER PRIMARY KEY,
            schedule_id INTEGER NOT NULL
                REFERENCES backup_verification_schedules(id),
            drilled_on TEXT NOT NULL,
            outcome TEXT NOT NULL
                CHECK (outcome IN ('passed', 'failed', 'partial')),
            schema_version INTEGER CHECK (schema_version IS NULL
                                          OR schema_version >= 1),
            duration_minutes INTEGER NOT NULL DEFAULT 0
                CHECK (duration_minutes >= 0),
            performed_by TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            UNIQUE (schedule_id, drilled_on)
        );
        CREATE INDEX backup_drill_results_schedule_idx
            ON backup_drill_results (schedule_id, drilled_on DESC, id);
        """,
    ),
    (
        95,
        "scheduling move suggestion runs",
        """
        CREATE TABLE move_suggestion_runs (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            as_of TEXT NOT NULL,
            expires_on TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'open'
                CHECK (status IN ('open', 'closed', 'expired')),
            recorded_by TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            CHECK (expires_on >= as_of)
        );
        CREATE INDEX move_suggestion_runs_status_idx
            ON move_suggestion_runs (status, expires_on, code);
        CREATE TABLE move_suggestion_lines (
            id INTEGER PRIMARY KEY,
            run_id INTEGER NOT NULL REFERENCES move_suggestion_runs(id),
            job_id INTEGER NOT NULL REFERENCES calibration_jobs(id),
            from_technician_id INTEGER NOT NULL REFERENCES technicians(id),
            to_technician_id INTEGER NOT NULL REFERENCES technicians(id),
            estimated_minutes INTEGER NOT NULL
                CHECK (estimated_minutes > 0),
            promised_on TEXT,
            backlog_weeks_saved TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending'
                CHECK (status IN ('pending', 'applied', 'skipped',
                                  'expired')),
            decided_by TEXT NOT NULL DEFAULT '',
            decided_on TEXT,
            detail TEXT NOT NULL DEFAULT '',
            rebalance_move_id INTEGER REFERENCES rebalance_moves(id),
            UNIQUE (run_id, job_id),
            CHECK (from_technician_id <> to_technician_id),
            CHECK ((status = 'pending') = (decided_on IS NULL)),
            CHECK ((status = 'applied') = (rebalance_move_id IS NOT NULL))
        );
        CREATE INDEX move_suggestion_lines_run_idx
            ON move_suggestion_lines (run_id, status, id);
        CREATE INDEX move_suggestion_lines_job_idx
            ON move_suggestion_lines (job_id, status, id);
        """,
    ),
    (
        96,
        "competency renewal bookings",
        """
        CREATE TABLE competency_renewal_bookings (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            technician_id INTEGER NOT NULL REFERENCES technicians(id),
            instrument_type TEXT NOT NULL,
            competency_id INTEGER NOT NULL
                REFERENCES technician_competencies(id),
            expires_on TEXT NOT NULL,
            session_on TEXT NOT NULL,
            provider TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'booked'
                CHECK (status IN ('booked', 'completed', 'cancelled',
                                  'no_show')),
            booked_by TEXT NOT NULL,
            booked_on TEXT NOT NULL,
            decided_by TEXT NOT NULL DEFAULT '',
            decided_on TEXT,
            new_competency_id INTEGER
                REFERENCES technician_competencies(id),
            note TEXT NOT NULL DEFAULT '',
            CHECK (session_on >= booked_on),
            CHECK ((status = 'booked') = (decided_on IS NULL)),
            CHECK ((status = 'completed')
                   = (new_competency_id IS NOT NULL))
        );
        CREATE UNIQUE INDEX renewal_bookings_open_idx
            ON competency_renewal_bookings (technician_id, instrument_type)
            WHERE status = 'booked';
        CREATE INDEX renewal_bookings_due_idx
            ON competency_renewal_bookings (status, session_on, code);
        """,
    ),
    (
        97,
        "public lookup rate limiting",
        """
        CREATE TABLE public_lookup_attempts (
            id INTEGER PRIMARY KEY,
            source_key TEXT NOT NULL,
            number TEXT NOT NULL,
            outcome TEXT NOT NULL
                CHECK (outcome IN ('found', 'not_found', 'blocked')),
            attempted_at TEXT NOT NULL
        );
        CREATE INDEX public_lookup_attempts_source_idx
            ON public_lookup_attempts (source_key, attempted_at, id);
        CREATE TABLE public_lookup_resets (
            id INTEGER PRIMARY KEY,
            source_key TEXT NOT NULL,
            reset_at TEXT NOT NULL,
            reset_by TEXT NOT NULL,
            reason TEXT NOT NULL
        );
        CREATE INDEX public_lookup_resets_source_idx
            ON public_lookup_resets (source_key, reset_at, id);
        """,
    ),
)
