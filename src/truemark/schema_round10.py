"""Round-10 migrations (versions 98+): budget improvement tracking
from sensitivity ranking, and measurement intercomparisons."""

ROUND10_MIGRATIONS: tuple[tuple[int, str, str], ...] = (
    (
        98,
        "budget improvement tracking",
        """
        CREATE TABLE budget_improvements (
            id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE,
            procedure_id INTEGER NOT NULL REFERENCES procedures(id),
            component_name TEXT NOT NULL, owner TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'open'
                CHECK (status IN ('open', 'in_progress', 'completed', 'abandoned')),
            baseline_estimate TEXT NOT NULL, baseline_share_pct TEXT NOT NULL,
            baseline_expanded TEXT NOT NULL, leverage_pct TEXT NOT NULL,
            target_estimate TEXT NOT NULL, opened_on TEXT NOT NULL,
            due_on TEXT NOT NULL, closed_on TEXT,
            outcome_note TEXT NOT NULL DEFAULT '', opened_by TEXT NOT NULL,
            CHECK (due_on >= opened_on)
        );
        CREATE INDEX budget_improvements_procedure_idx
            ON budget_improvements (procedure_id, status);
        CREATE TABLE budget_improvement_updates (
            id INTEGER PRIMARY KEY,
            improvement_id INTEGER NOT NULL REFERENCES budget_improvements(id),
            recorded_on TEXT NOT NULL, recorded_by TEXT NOT NULL,
            component_estimate TEXT NOT NULL, share_pct TEXT NOT NULL,
            expanded TEXT NOT NULL, note TEXT NOT NULL DEFAULT ''
        );
        CREATE INDEX budget_improvement_updates_idx
            ON budget_improvement_updates (improvement_id, recorded_on);
        """,
    ),
    (
        99,
        "measurement intercomparisons",
        """
        CREATE TABLE intercomparisons (
            id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE,
            title TEXT NOT NULL, measurand TEXT NOT NULL, unit TEXT NOT NULL,
            reference_value TEXT NOT NULL, reference_uncertainty TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'open'
                CHECK (status IN ('open', 'closed', 'cancelled')),
            opened_on TEXT NOT NULL, closes_on TEXT NOT NULL,
            opened_by TEXT NOT NULL, closed_on TEXT,
            note TEXT NOT NULL DEFAULT '', CHECK (closes_on >= opened_on)
        );
        CREATE TABLE intercomparison_results (
            id INTEGER PRIMARY KEY,
            intercomparison_id INTEGER NOT NULL REFERENCES intercomparisons(id),
            participant TEXT NOT NULL, value TEXT NOT NULL,
            uncertainty TEXT NOT NULL, reported_on TEXT NOT NULL,
            reported_by TEXT NOT NULL, note TEXT NOT NULL DEFAULT '',
            UNIQUE (intercomparison_id, participant)
        );
        CREATE INDEX intercomparison_results_idx
            ON intercomparison_results (intercomparison_id, participant);
        """,
    ),
    (
        100,
        "accreditation audit readiness checklists",
        """
        CREATE TABLE audit_readiness (
            id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE,
            accrediting_body TEXT NOT NULL, owner TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'open'
                CHECK (status IN ('open', 'ready', 'cancelled')),
            opened_on TEXT NOT NULL, audit_on TEXT NOT NULL,
            opened_by TEXT NOT NULL, closed_on TEXT,
            note TEXT NOT NULL DEFAULT '', CHECK (audit_on >= opened_on)
        );
        CREATE TABLE readiness_items (
            id INTEGER PRIMARY KEY,
            readiness_id INTEGER NOT NULL REFERENCES audit_readiness(id),
            item_key TEXT NOT NULL, category TEXT NOT NULL,
            title TEXT NOT NULL, required INTEGER NOT NULL DEFAULT 1
                CHECK (required IN (0, 1)),
            status TEXT NOT NULL DEFAULT 'pending'
                CHECK (status IN ('pending', 'done', 'waived')),
            evidence TEXT NOT NULL DEFAULT '', checked_by TEXT NOT NULL DEFAULT '',
            checked_on TEXT, UNIQUE (readiness_id, item_key)
        );
        CREATE INDEX readiness_items_idx
            ON readiness_items (readiness_id, status);
        """,
    ),
    (
        101,
        "customer onboarding workflow",
        """
        CREATE TABLE customer_onboardings (
            id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE,
            customer_id INTEGER NOT NULL REFERENCES customers(id),
            owner TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'in_progress'
                CHECK (status IN ('in_progress', 'active', 'abandoned')),
            started_on TEXT NOT NULL, target_on TEXT NOT NULL,
            started_by TEXT NOT NULL, finished_on TEXT,
            note TEXT NOT NULL DEFAULT '', CHECK (target_on >= started_on)
        );
        CREATE TABLE onboarding_steps (
            id INTEGER PRIMARY KEY,
            onboarding_id INTEGER NOT NULL REFERENCES customer_onboardings(id),
            step_key TEXT NOT NULL, title TEXT NOT NULL,
            position INTEGER NOT NULL, required INTEGER NOT NULL DEFAULT 1
                CHECK (required IN (0, 1)),
            status TEXT NOT NULL DEFAULT 'pending'
                CHECK (status IN ('pending', 'done', 'waived')),
            note TEXT NOT NULL DEFAULT '', done_by TEXT NOT NULL DEFAULT '',
            done_on TEXT, UNIQUE (onboarding_id, step_key)
        );
        CREATE INDEX onboarding_steps_idx
            ON onboarding_steps (onboarding_id, position);
        """,
    ),
    (
        102,
        "invoice payment plans",
        """
        CREATE TABLE invoice_payment_plans (
            id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE,
            invoice_id INTEGER NOT NULL REFERENCES invoices(id),
            status TEXT NOT NULL DEFAULT 'active'
                CHECK (status IN ('active', 'completed', 'cancelled')),
            created_on TEXT NOT NULL, created_by TEXT NOT NULL,
            closed_on TEXT, note TEXT NOT NULL DEFAULT ''
        );
        CREATE UNIQUE INDEX payment_plans_active_idx
            ON invoice_payment_plans (invoice_id) WHERE status = 'active';
        CREATE TABLE payment_plan_installments (
            id INTEGER PRIMARY KEY,
            plan_id INTEGER NOT NULL REFERENCES invoice_payment_plans(id),
            position INTEGER NOT NULL CHECK (position >= 1),
            due_on TEXT NOT NULL,
            amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
            status TEXT NOT NULL DEFAULT 'pending'
                CHECK (status IN ('pending', 'paid', 'cancelled')),
            payment_id INTEGER REFERENCES payments(id),
            paid_on TEXT, note TEXT NOT NULL DEFAULT '',
            UNIQUE (plan_id, position),
            CHECK ((status = 'paid') = (payment_id IS NOT NULL))
        );
        CREATE INDEX installments_plan_idx
            ON payment_plan_installments (plan_id, position);
        CREATE INDEX installments_due_idx
            ON payment_plan_installments (status, due_on);
        """,
    ),
    (
        103,
        "technician skill-gap training plans",
        """
        CREATE TABLE training_plans (
            id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE,
            technician_id INTEGER NOT NULL REFERENCES technicians(id),
            instrument_type TEXT NOT NULL,
            target_level INTEGER NOT NULL CHECK (target_level BETWEEN 1 AND 5),
            baseline_level INTEGER NOT NULL CHECK (baseline_level BETWEEN 0 AND 5),
            status TEXT NOT NULL DEFAULT 'open'
                CHECK (status IN ('open', 'completed', 'cancelled')),
            mentor TEXT NOT NULL, opened_on TEXT NOT NULL,
            due_on TEXT NOT NULL, opened_by TEXT NOT NULL,
            closed_on TEXT, note TEXT NOT NULL DEFAULT '',
            CHECK (due_on >= opened_on), CHECK (target_level > baseline_level)
        );
        CREATE UNIQUE INDEX training_plans_open_idx
            ON training_plans (technician_id, instrument_type) WHERE status = 'open';
        CREATE TABLE training_plan_items (
            id INTEGER PRIMARY KEY,
            plan_id INTEGER NOT NULL REFERENCES training_plans(id),
            item_key TEXT NOT NULL, title TEXT NOT NULL,
            kind TEXT NOT NULL
                CHECK (kind IN ('course', 'supervised', 'assessment', 'reading')),
            position INTEGER NOT NULL CHECK (position >= 1),
            required INTEGER NOT NULL DEFAULT 1 CHECK (required IN (0, 1)),
            status TEXT NOT NULL DEFAULT 'pending'
                CHECK (status IN ('pending', 'done', 'waived')),
            evidence TEXT NOT NULL DEFAULT '', done_by TEXT NOT NULL DEFAULT '',
            done_on TEXT, UNIQUE (plan_id, item_key)
        );
        CREATE INDEX training_plan_items_idx
            ON training_plan_items (plan_id, position);
        """,
    ),
    (
        104,
        "document revision sections for version diff",
        """
        CREATE TABLE document_revision_sections (
            id INTEGER PRIMARY KEY,
            revision_id INTEGER NOT NULL REFERENCES document_revisions(id),
            section_key TEXT NOT NULL, title TEXT NOT NULL,
            body TEXT NOT NULL DEFAULT '',
            position INTEGER NOT NULL CHECK (position >= 1),
            UNIQUE (revision_id, section_key),
            UNIQUE (revision_id, position)
        );
        CREATE INDEX revision_sections_idx
            ON document_revision_sections (revision_id, position);
        """,
    ),
    (
        105,
        "data quality rules, evaluation runs and findings",
        """
        CREATE TABLE data_quality_rules (
            id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE,
            entity_kind TEXT NOT NULL, check_kind TEXT NOT NULL,
            severity TEXT NOT NULL DEFAULT 'medium'
                CHECK (severity IN ('low', 'medium', 'high', 'critical')),
            threshold_days INTEGER NOT NULL DEFAULT 0
                CHECK (threshold_days BETWEEN 0 AND 3650),
            active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
            created_on TEXT NOT NULL, created_by TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            UNIQUE (entity_kind, check_kind, threshold_days, severity)
        );
        CREATE INDEX dq_rules_active_idx
            ON data_quality_rules (active, entity_kind, check_kind);
        CREATE TABLE data_quality_runs (
            id INTEGER PRIMARY KEY, as_of TEXT NOT NULL,
            run_on TEXT NOT NULL, run_by TEXT NOT NULL,
            rules_evaluated INTEGER NOT NULL CHECK (rules_evaluated >= 0),
            findings_count INTEGER NOT NULL CHECK (findings_count >= 0),
            suppressed_count INTEGER NOT NULL DEFAULT 0
                CHECK (suppressed_count >= 0),
            note TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE data_quality_findings (
            id INTEGER PRIMARY KEY,
            run_id INTEGER NOT NULL REFERENCES data_quality_runs(id),
            rule_id INTEGER NOT NULL REFERENCES data_quality_rules(id),
            entity_kind TEXT NOT NULL, entity_id INTEGER NOT NULL,
            entity_code TEXT NOT NULL, severity TEXT NOT NULL
                CHECK (severity IN ('low', 'medium', 'high', 'critical')),
            detail TEXT NOT NULL, age_days INTEGER,
            status TEXT NOT NULL DEFAULT 'open'
                CHECK (status IN ('open', 'acknowledged', 'resolved', 'waived')),
            resolution_note TEXT NOT NULL DEFAULT '',
            resolved_by TEXT NOT NULL DEFAULT '', resolved_on TEXT,
            UNIQUE (run_id, rule_id, entity_id)
        );
        CREATE INDEX dq_findings_run_idx
            ON data_quality_findings (run_id, status, severity);
        CREATE INDEX dq_findings_entity_idx
            ON data_quality_findings (entity_kind, entity_id, status);
        """,
    ),
    (
        106,
        "capacity what-if plans against a scenario",
        """
        CREATE TABLE capacity_whatifs (
            id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE,
            scenario_id INTEGER NOT NULL REFERENCES capacity_scenarios(id),
            name TEXT NOT NULL,
            extra_minutes_per_week INTEGER NOT NULL DEFAULT 0
                CHECK (extra_minutes_per_week BETWEEN 0 AND 100800),
            available_pct TEXT NOT NULL DEFAULT '0',
            demand_multiplier TEXT,
            status TEXT NOT NULL DEFAULT 'draft'
                CHECK (status IN ('draft', 'adopted', 'discarded')),
            created_on TEXT NOT NULL, created_by TEXT NOT NULL,
            decided_on TEXT, decision_note TEXT NOT NULL DEFAULT '',
            note TEXT NOT NULL DEFAULT ''
        );
        CREATE INDEX capacity_whatifs_scenario_idx
            ON capacity_whatifs (scenario_id, status);
        """,
    ),
    (
        107,
        "data quality finding suppressions with expiry",
        """
        CREATE TABLE data_quality_suppressions (
            id INTEGER PRIMARY KEY,
            rule_id INTEGER NOT NULL REFERENCES data_quality_rules(id),
            entity_id INTEGER NOT NULL, entity_code TEXT NOT NULL,
            reason TEXT NOT NULL, suppressed_by TEXT NOT NULL,
            suppressed_on TEXT NOT NULL, until_on TEXT NOT NULL,
            lifted_by TEXT NOT NULL DEFAULT '', lifted_on TEXT,
            CHECK (until_on >= suppressed_on),
            UNIQUE (rule_id, entity_id, until_on)
        );
        CREATE INDEX dq_suppressions_rule_idx
            ON data_quality_suppressions (rule_id, until_on);
        """,
    ),
)
