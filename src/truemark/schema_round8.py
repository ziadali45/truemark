"""Round 8 migrations (versions 79-84).

Certificate signatures are stored apart from the certificate row so
signing never edits an issued certificate; the payload hash and the
previous link in the amendment chain are frozen at signing time.
PT participants carry the circulation and submission-window state
that the scored results alone cannot express. Instrument
criticality is one assessed row per instrument, replaced on
reassessment rather than accumulated. Complaint classifications
keep the root-cause taxonomy apart from the free-text root cause,
and method validations store plan, criteria and results apart so
the verdict is computed from evidence, never typed in.
Subcontractor audits keep the risk band and interval that set
their due date, so a reschedule never rewrites why the audit was
due. Escalation clauses store the index, percent and cap apart
from each application, whose item rows snapshot every price the
application moved. Promise renegotiations keep every superseded
date and amount, so a moved promise never erases the commitment
it replaced. Credit holds are one active row per customer, placed
manually or by the level-4 sweep and released with a reason.
Programme links tie each planned date to the real audit scheduled
for it, so outcomes read back from the audit itself. Version 84
rebuilds invoice_reminders: its level check still capped at 3
from before the four-level policy existed, so a level-4 reminder
could never be recorded.
"""

ROUND8_MIGRATIONS: tuple[tuple[int, str, str], ...] = (
    (
        79,
        "certificate signatures, PT participants, instrument criticality",
        """
        CREATE TABLE certificate_signatures (
            id INTEGER PRIMARY KEY,
            certificate_id INTEGER NOT NULL UNIQUE REFERENCES certificates(id),
            algorithm TEXT NOT NULL CHECK (algorithm = 'hmac-sha256'),
            key_id TEXT NOT NULL,
            payload_hash TEXT NOT NULL,
            previous_hash TEXT NOT NULL,
            signature TEXT NOT NULL,
            signed_on TEXT NOT NULL,
            signed_by TEXT NOT NULL
        );
        CREATE TABLE pt_participants (
            id INTEGER PRIMARY KEY,
            round_id INTEGER NOT NULL REFERENCES pt_rounds(id),
            participant_code TEXT NOT NULL,
            participant_name TEXT NOT NULL DEFAULT '',
            is_own_lab INTEGER NOT NULL DEFAULT 0 CHECK (is_own_lab IN (0, 1)),
            circulation_position INTEGER NOT NULL CHECK (circulation_position >= 1),
            status TEXT NOT NULL DEFAULT 'enrolled'
                CHECK (status IN ('enrolled', 'dispatched', 'received',
                                  'returned', 'withdrawn')),
            sample_dispatched_on TEXT,
            sample_received_on TEXT,
            sample_returned_on TEXT,
            submission_deadline TEXT,
            late_accepted_on TEXT,
            late_accepted_by TEXT NOT NULL DEFAULT '',
            late_reason TEXT NOT NULL DEFAULT '',
            UNIQUE (round_id, participant_code),
            UNIQUE (round_id, circulation_position)
        );
        CREATE INDEX pt_participants_round_idx
            ON pt_participants (round_id, circulation_position);
        CREATE TABLE instrument_criticality (
            instrument_id INTEGER PRIMARY KEY REFERENCES instruments(id),
            criticality_class TEXT NOT NULL
                CHECK (criticality_class IN ('critical', 'high', 'standard', 'low')),
            rationale TEXT NOT NULL,
            assessed_on TEXT NOT NULL,
            assessed_by TEXT NOT NULL,
            review_due_on TEXT NOT NULL
        );
        CREATE INDEX instrument_criticality_review_idx
            ON instrument_criticality (review_due_on, criticality_class);
        """,
    ),
    (
        80,
        "complaint classifications and method validations",
        """
        CREATE TABLE complaint_classifications (
            complaint_id INTEGER PRIMARY KEY REFERENCES complaints(id),
            root_cause_category TEXT NOT NULL,
            subcategory TEXT NOT NULL,
            rationale TEXT NOT NULL DEFAULT '',
            classified_on TEXT NOT NULL,
            classified_by TEXT NOT NULL
        );
        CREATE INDEX complaint_classifications_category_idx
            ON complaint_classifications (root_cause_category, subcategory);
        CREATE TABLE method_validations (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            title TEXT NOT NULL,
            method_ref TEXT NOT NULL,
            procedure_id INTEGER REFERENCES procedures(id),
            status TEXT NOT NULL DEFAULT 'planned'
                CHECK (status IN ('planned', 'running', 'completed',
                                  'approved', 'rejected')),
            owner TEXT NOT NULL DEFAULT '',
            planned_on TEXT NOT NULL,
            due_on TEXT,
            conclusion TEXT NOT NULL DEFAULT '',
            decided_on TEXT,
            decided_by TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE validation_criteria (
            id INTEGER PRIMARY KEY,
            validation_id INTEGER NOT NULL REFERENCES method_validations(id),
            parameter TEXT NOT NULL,
            criterion_kind TEXT NOT NULL
                CHECK (criterion_kind IN ('max_bias', 'max_rsd',
                                          'min_recovery', 'max_uncertainty')),
            limit_value TEXT NOT NULL,
            unit TEXT NOT NULL DEFAULT '',
            UNIQUE (validation_id, parameter, criterion_kind)
        );
        CREATE TABLE validation_results (
            id INTEGER PRIMARY KEY,
            criterion_id INTEGER NOT NULL REFERENCES validation_criteria(id),
            observed_value TEXT NOT NULL,
            measured_on TEXT NOT NULL,
            recorded_by TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT ''
        );
        CREATE INDEX validation_results_criterion_idx
            ON validation_results (criterion_id, measured_on);
        """,
    ),
    (
        81,
        "subcontractor audits and price escalation clauses",
        """
        CREATE TABLE subcontractor_audits (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            subcontractor_id INTEGER NOT NULL REFERENCES subcontractors(id),
            evaluation_id INTEGER REFERENCES supplier_evaluations(id),
            risk_band TEXT NOT NULL
                CHECK (risk_band IN ('low', 'medium', 'high', 'critical')),
            interval_months INTEGER NOT NULL CHECK (interval_months >= 1),
            planned_on TEXT NOT NULL,
            due_on TEXT NOT NULL,
            scheduled_on TEXT,
            auditor TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'planned'
                CHECK (status IN ('planned', 'scheduled', 'completed', 'cancelled')),
            completed_on TEXT,
            outcome TEXT NOT NULL DEFAULT ''
                CHECK (outcome IN ('', 'pass', 'conditional', 'fail')),
            findings TEXT NOT NULL DEFAULT '',
            reschedule_count INTEGER NOT NULL DEFAULT 0,
            last_reason TEXT NOT NULL DEFAULT ''
        );
        CREATE INDEX subcontractor_audits_sub_idx
            ON subcontractor_audits (subcontractor_id, status);
        CREATE INDEX subcontractor_audits_due_idx
            ON subcontractor_audits (status, due_on);
        CREATE TABLE escalation_clauses (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            contract_id INTEGER NOT NULL REFERENCES service_contracts(id),
            index_name TEXT NOT NULL,
            percent TEXT NOT NULL,
            cap_percent TEXT,
            effective_on TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'active'
                CHECK (status IN ('active', 'retired')),
            created_by TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT ''
        );
        CREATE INDEX escalation_clauses_contract_idx
            ON escalation_clauses (contract_id, status);
        CREATE TABLE escalation_applications (
            id INTEGER PRIMARY KEY,
            clause_id INTEGER NOT NULL REFERENCES escalation_clauses(id),
            price_list_id INTEGER NOT NULL REFERENCES price_lists(id),
            applied_on TEXT NOT NULL,
            applied_by TEXT NOT NULL,
            applied_percent TEXT NOT NULL,
            item_count INTEGER NOT NULL,
            total_before_cents INTEGER NOT NULL,
            total_after_cents INTEGER NOT NULL,
            UNIQUE (clause_id, price_list_id)
        );
        CREATE TABLE escalation_application_items (
            id INTEGER PRIMARY KEY,
            application_id INTEGER NOT NULL
                REFERENCES escalation_applications(id),
            procedure_id INTEGER NOT NULL REFERENCES procedures(id),
            old_price_cents INTEGER NOT NULL,
            new_price_cents INTEGER NOT NULL
        );
        CREATE INDEX escalation_application_items_app_idx
            ON escalation_application_items (application_id, procedure_id);
        """,
    ),
    (
        82,
        "indexes for hot lookups proven by query plans",
        """
        CREATE INDEX certificates_job_status_idx
            ON certificates (job_id, status);
        CREATE INDEX invoices_customer_status_idx
            ON invoices (customer_id, status);
        CREATE INDEX subcontract_orders_lab_idx
            ON subcontract_orders (subcontractor_id, status, returned_on);
        CREATE INDEX price_lists_status_from_idx
            ON price_lists (status, effective_from);
        CREATE INDEX method_validations_due_idx
            ON method_validations (status, due_on);
        CREATE INDEX jobs_technician_status_idx
            ON calibration_jobs (technician_id, status);
        """,
    ),
    (
        83,
        "promise renegotiations, credit holds, programme links",
        """
        CREATE TABLE promise_renegotiations (
            id INTEGER PRIMARY KEY,
            promise_id INTEGER NOT NULL REFERENCES invoice_promises(id),
            old_promised_on TEXT NOT NULL,
            new_promised_on TEXT NOT NULL,
            old_amount_cents INTEGER NOT NULL CHECK (old_amount_cents > 0),
            new_amount_cents INTEGER NOT NULL CHECK (new_amount_cents > 0),
            reason TEXT NOT NULL,
            renegotiated_by TEXT NOT NULL,
            renegotiated_on TEXT NOT NULL,
            CHECK (new_promised_on >= renegotiated_on)
        );
        CREATE INDEX promise_renegotiations_promise_idx
            ON promise_renegotiations (promise_id, renegotiated_on);
        CREATE TABLE customer_credit_holds (
            id INTEGER PRIMARY KEY,
            customer_id INTEGER NOT NULL REFERENCES customers(id),
            invoice_id INTEGER REFERENCES invoices(id),
            source TEXT NOT NULL CHECK (source IN ('manual', 'level4')),
            status TEXT NOT NULL DEFAULT 'active'
                CHECK (status IN ('active', 'released')),
            reason TEXT NOT NULL,
            placed_by TEXT NOT NULL,
            placed_on TEXT NOT NULL,
            released_by TEXT NOT NULL DEFAULT '',
            released_on TEXT,
            release_reason TEXT NOT NULL DEFAULT '',
            CHECK ((status = 'active') = (released_on IS NULL)),
            CHECK (released_on IS NULL OR released_on >= placed_on)
        );
        CREATE UNIQUE INDEX customer_credit_holds_active_idx
            ON customer_credit_holds (customer_id) WHERE status = 'active';
        CREATE INDEX customer_credit_holds_customer_idx
            ON customer_credit_holds (customer_id, placed_on);
        CREATE TABLE audit_programme_links (
            id INTEGER PRIMARY KEY,
            entry_id INTEGER NOT NULL REFERENCES audit_programme_entries(id),
            audit_id INTEGER NOT NULL UNIQUE REFERENCES internal_audits(id),
            planned_on TEXT NOT NULL,
            linked_by TEXT NOT NULL,
            linked_on TEXT NOT NULL,
            UNIQUE (entry_id, planned_on)
        );
        CREATE INDEX audit_programme_links_entry_idx
            ON audit_programme_links (entry_id, planned_on);
        """,
    ),
    (
        84,
        "allow level-4 invoice reminders",
        """
        CREATE TABLE invoice_reminders_new (
            id INTEGER PRIMARY KEY,
            invoice_id INTEGER NOT NULL REFERENCES invoices(id),
            level INTEGER NOT NULL CHECK (level BETWEEN 1 AND 4),
            sent_on TEXT NOT NULL,
            sent_by TEXT NOT NULL,
            channel TEXT NOT NULL DEFAULT 'email'
                CHECK (channel IN ('email', 'phone', 'letter', 'other')),
            note TEXT NOT NULL DEFAULT '',
            UNIQUE (invoice_id, level)
        );
        INSERT INTO invoice_reminders_new
            (id, invoice_id, level, sent_on, sent_by, channel, note)
            SELECT id, invoice_id, level, sent_on, sent_by, channel, note
            FROM invoice_reminders;
        DROP TABLE invoice_reminders;
        ALTER TABLE invoice_reminders_new RENAME TO invoice_reminders;
        CREATE INDEX invoice_reminders_invoice_idx
            ON invoice_reminders (invoice_id);
        """,
    ),
)
