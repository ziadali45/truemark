"""Append-only schema migrations.

Migrations are never edited after release; a schema change is a new entry.
Versions must be contiguous starting at 1 — the store checks this before
applying anything, and each migration applies inside one transaction.
"""

MIGRATIONS: tuple[tuple[int, str, str], ...] = (
    (
        1,
        "audit trail",
        """
        CREATE TABLE audit_entries (
            id INTEGER PRIMARY KEY,
            actor TEXT NOT NULL CHECK (length(trim(actor)) > 0),
            action TEXT NOT NULL,
            entity_type TEXT NOT NULL,
            entity_id INTEGER NOT NULL,
            detail TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE INDEX audit_entity_idx ON audit_entries (entity_type, entity_id);
        """,
    ),
    (
        2,
        "customers",
        """
        CREATE TABLE customers (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            email TEXT NOT NULL DEFAULT '',
            active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1))
        );
        """,
    ),
    (
        3,
        "technicians",
        """
CREATE TABLE technicians (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            email TEXT NOT NULL DEFAULT '',
            competency_level INTEGER NOT NULL CHECK (competency_level BETWEEN 1 AND 5),
            active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1))
        );
        """,
    ),
    (
        4,
        "reference standards",
        """
CREATE TABLE reference_standards (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            serial TEXT NOT NULL,
            traceability_ref TEXT NOT NULL,
            calibrated_on TEXT NOT NULL,
            expires_on TEXT NOT NULL,
            uncertainty TEXT NOT NULL,
            unit TEXT NOT NULL,
            active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
            CHECK (expires_on > calibrated_on)
        );
        """,
    ),
    (
        5,
        "instruments",
        """
CREATE TABLE instruments (
            id INTEGER PRIMARY KEY,
            customer_id INTEGER NOT NULL REFERENCES customers(id),
            code TEXT NOT NULL,
            description TEXT NOT NULL,
            manufacturer TEXT NOT NULL DEFAULT '',
            model TEXT NOT NULL DEFAULT '',
            serial TEXT NOT NULL,
            interval_months INTEGER NOT NULL CHECK (interval_months BETWEEN 1 AND 120),
            last_calibrated_on TEXT,
            next_due_on TEXT,
            status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'retired')),
            UNIQUE (customer_id, code),
            UNIQUE (customer_id, serial)
        );
        CREATE INDEX instruments_due_idx ON instruments (next_due_on);
        """,
    ),
    (
        6,
        "calibration jobs",
        """
CREATE TABLE calibration_jobs (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            instrument_id INTEGER NOT NULL REFERENCES instruments(id),
            technician_id INTEGER REFERENCES technicians(id),
            standard_id INTEGER REFERENCES reference_standards(id),
            status TEXT NOT NULL DEFAULT 'received' CHECK (status IN
                ('received','scheduled','in_progress','on_hold',
                 'awaiting_review','completed','cancelled')),
            received_on TEXT NOT NULL,
            promised_on TEXT,
            completed_on TEXT,
            price_cents INTEGER NOT NULL DEFAULT 0 CHECK (price_cents >= 0),
            notes TEXT NOT NULL DEFAULT ''
        );
        CREATE INDEX jobs_status_idx ON calibration_jobs (status);
        CREATE INDEX jobs_instrument_idx ON calibration_jobs (instrument_id);
        """,
    ),
    (
        7,
        "measurement points",
        """
        CREATE TABLE measurement_points (
            id INTEGER PRIMARY KEY,
            job_id INTEGER NOT NULL REFERENCES calibration_jobs(id),
            label TEXT NOT NULL,
            nominal TEXT NOT NULL,
            unit TEXT NOT NULL,
            tolerance_plus TEXT NOT NULL,
            tolerance_minus TEXT NOT NULL,
            uncertainty TEXT NOT NULL,
            as_found TEXT,
            as_left TEXT,
            UNIQUE (job_id, label)
        );
        CREATE INDEX measurements_job_idx ON measurement_points (job_id);
        """,
    ),
    (
        8,
        "nonconformances",
        """
        CREATE TABLE nonconformances (
            id INTEGER PRIMARY KEY,
            job_id INTEGER NOT NULL REFERENCES calibration_jobs(id),
            code TEXT NOT NULL UNIQUE,
            severity TEXT NOT NULL CHECK (severity IN ('minor', 'major', 'critical')),
            description TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'closed')),
            opened_by TEXT NOT NULL,
            opened_on TEXT NOT NULL,
            closed_by TEXT NOT NULL DEFAULT '',
            closed_on TEXT,
            resolution TEXT NOT NULL DEFAULT ''
        );
        CREATE INDEX nonconf_job_idx ON nonconformances (job_id, status);
        """,
    ),
    (
        9,
        "certificates",
        """
        CREATE TABLE certificates (
            id INTEGER PRIMARY KEY,
            job_id INTEGER NOT NULL UNIQUE REFERENCES calibration_jobs(id),
            number TEXT NOT NULL UNIQUE,
            issued_on TEXT NOT NULL,
            issued_by TEXT NOT NULL,
            result TEXT NOT NULL CHECK (result IN ('pass', 'fail', 'indeterminate')),
            next_due_on TEXT NOT NULL
        );
        """,
    ),
    (
        10,
        "invoices",
        """
        CREATE TABLE invoices (
            id INTEGER PRIMARY KEY,
            customer_id INTEGER NOT NULL REFERENCES customers(id),
            number TEXT NOT NULL UNIQUE,
            status TEXT NOT NULL DEFAULT 'draft'
                CHECK (status IN ('draft', 'issued', 'paid', 'void')),
            issued_on TEXT
        );
        CREATE TABLE invoice_lines (
            id INTEGER PRIMARY KEY,
            invoice_id INTEGER NOT NULL REFERENCES invoices(id),
            job_id INTEGER NOT NULL UNIQUE REFERENCES calibration_jobs(id),
            description TEXT NOT NULL,
            amount_cents INTEGER NOT NULL CHECK (amount_cents >= 0)
        );
        CREATE INDEX invoice_lines_invoice_idx ON invoice_lines (invoice_id);
        """,
    ),
    (
        11,
        "instrument type",
        """
        ALTER TABLE instruments ADD COLUMN instrument_type TEXT NOT NULL DEFAULT '';
        """,
    ),
    (
        12,
        "calibration procedures",
        """
        CREATE TABLE procedures (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            instrument_type TEXT NOT NULL,
            required_competency INTEGER NOT NULL
                CHECK (required_competency BETWEEN 1 AND 5),
            active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1))
        );
        CREATE TABLE procedure_points (
            id INTEGER PRIMARY KEY,
            procedure_id INTEGER NOT NULL REFERENCES procedures(id),
            label TEXT NOT NULL,
            nominal TEXT NOT NULL,
            unit TEXT NOT NULL,
            tolerance_plus TEXT NOT NULL,
            tolerance_minus TEXT NOT NULL,
            uncertainty TEXT NOT NULL,
            sort_order INTEGER NOT NULL DEFAULT 0,
            UNIQUE (procedure_id, label)
        );
        CREATE INDEX procedure_points_procedure_idx
            ON procedure_points (procedure_id, sort_order);
        """,
    ),
    (
        13,
        "job procedure link",
        """
        ALTER TABLE calibration_jobs ADD COLUMN procedure_id INTEGER
            REFERENCES procedures(id);
        """,
    ),
    (
        14,
        "uncertainty budget components",
        """
        CREATE TABLE uncertainty_components (
            id INTEGER PRIMARY KEY,
            procedure_id INTEGER NOT NULL REFERENCES procedures(id),
            name TEXT NOT NULL,
            kind TEXT NOT NULL CHECK (kind IN ('type_a', 'type_b')),
            distribution TEXT NOT NULL CHECK (distribution IN
                ('normal', 'rectangular', 'triangular', 'u_shaped')),
            estimate TEXT NOT NULL,
            sensitivity TEXT NOT NULL DEFAULT '1',
            degrees_of_freedom INTEGER
                CHECK (degrees_of_freedom IS NULL OR degrees_of_freedom >= 1),
            source TEXT NOT NULL DEFAULT '',
            UNIQUE (procedure_id, name)
        );
        CREATE INDEX uncertainty_components_procedure_idx
            ON uncertainty_components (procedure_id);
        """,
    ),
    (
        15,
        "job decision rule",
        """
        ALTER TABLE calibration_jobs ADD COLUMN decision_rule TEXT NOT NULL
            DEFAULT 'guard_band'
            CHECK (decision_rule IN ('guard_band', 'simple'));
        """,
    ),
    (
        16,
        "certificate uncertainty snapshot",
        """
        ALTER TABLE certificates ADD COLUMN decision_rule TEXT NOT NULL
            DEFAULT 'guard_band'
            CHECK (decision_rule IN ('guard_band', 'simple'));
        ALTER TABLE certificates ADD COLUMN combined_uncertainty TEXT;
        ALTER TABLE certificates ADD COLUMN expanded_uncertainty TEXT;
        ALTER TABLE certificates ADD COLUMN coverage_factor TEXT;
        ALTER TABLE certificates ADD COLUMN uncertainty_unit TEXT NOT NULL DEFAULT '';
        CREATE TABLE certificate_budget_components (
            id INTEGER PRIMARY KEY,
            certificate_id INTEGER NOT NULL REFERENCES certificates(id),
            name TEXT NOT NULL,
            kind TEXT NOT NULL,
            distribution TEXT NOT NULL,
            estimate TEXT NOT NULL,
            sensitivity TEXT NOT NULL,
            standard_uncertainty TEXT NOT NULL,
            contribution TEXT NOT NULL,
            source TEXT NOT NULL DEFAULT '',
            UNIQUE (certificate_id, name)
        );
        CREATE INDEX certificate_budget_certificate_idx
            ON certificate_budget_components (certificate_id);
        """,
    ),
    (
        17,
        "standard traceability parent",
        """
        ALTER TABLE reference_standards ADD COLUMN parent_standard_id INTEGER
            REFERENCES reference_standards(id);
        CREATE INDEX standards_parent_idx
            ON reference_standards (parent_standard_id);
        """,
    ),
    (
        18,
        "standard out-of-tolerance findings",
        """
        CREATE TABLE standard_findings (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            standard_id INTEGER NOT NULL REFERENCES reference_standards(id),
            found_on TEXT NOT NULL,
            deviation TEXT NOT NULL,
            description TEXT NOT NULL,
            reported_by TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'closed')),
            closed_by TEXT NOT NULL DEFAULT '',
            closed_on TEXT,
            resolution TEXT NOT NULL DEFAULT ''
        );
        CREATE INDEX standard_findings_standard_idx
            ON standard_findings (standard_id, status);
        """,
    ),
    (
        19,
        "instrument custody events and customer address",
        """
        ALTER TABLE customers ADD COLUMN address TEXT NOT NULL DEFAULT '';
        CREATE TABLE custody_events (
            id INTEGER PRIMARY KEY,
            instrument_id INTEGER NOT NULL REFERENCES instruments(id),
            job_id INTEGER REFERENCES calibration_jobs(id),
            event_type TEXT NOT NULL
                CHECK (event_type IN ('check_in', 'check_out', 'transfer')),
            condition TEXT NOT NULL DEFAULT ''
                CHECK (condition IN ('', 'good', 'worn', 'damaged')),
            location TEXT NOT NULL,
            handled_by TEXT NOT NULL,
            notes TEXT NOT NULL DEFAULT '',
            expected_return_on TEXT,
            occurred_on TEXT NOT NULL
        );
        CREATE INDEX custody_events_instrument_idx
            ON custody_events (instrument_id, occurred_on, id);
        """,
    ),
    (
        20,
        "quotations with priced lines and procedure list price",
        """
        ALTER TABLE procedures ADD COLUMN price_cents INTEGER NOT NULL DEFAULT 0;
        CREATE TABLE quotations (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            customer_id INTEGER NOT NULL REFERENCES customers(id),
            status TEXT NOT NULL DEFAULT 'draft'
                CHECK (status IN ('draft', 'sent', 'accepted', 'declined', 'expired')),
            issued_on TEXT NOT NULL,
            valid_until TEXT NOT NULL,
            notes TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE quote_lines (
            id INTEGER PRIMARY KEY,
            quotation_id INTEGER NOT NULL REFERENCES quotations(id),
            instrument_id INTEGER NOT NULL REFERENCES instruments(id),
            procedure_id INTEGER REFERENCES procedures(id),
            description TEXT NOT NULL,
            unit_price_cents INTEGER NOT NULL CHECK (unit_price_cents >= 0),
            job_id INTEGER REFERENCES calibration_jobs(id)
        );
        CREATE INDEX quote_lines_quotation_idx ON quote_lines (quotation_id, id);
        """,
    ),
    (
        21,
        "invoice payments and credit notes",
        """
        CREATE TABLE payments (
            id INTEGER PRIMARY KEY,
            invoice_id INTEGER NOT NULL REFERENCES invoices(id),
            amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
            method TEXT NOT NULL,
            reference TEXT NOT NULL DEFAULT '',
            received_on TEXT NOT NULL,
            recorded_by TEXT NOT NULL
        );
        CREATE INDEX payments_invoice_idx ON payments (invoice_id, received_on, id);
        CREATE TABLE credit_notes (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            invoice_id INTEGER NOT NULL REFERENCES invoices(id),
            amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
            reason TEXT NOT NULL,
            issued_on TEXT NOT NULL,
            issued_by TEXT NOT NULL
        );
        CREATE INDEX credit_notes_invoice_idx ON credit_notes (invoice_id, issued_on, id);
        """,
    ),
    (
        22,
        "environmental condition readings and procedure limits",
        """
        CREATE TABLE environment_readings (
            id INTEGER PRIMARY KEY,
            location TEXT NOT NULL,
            temperature_c TEXT NOT NULL,
            humidity_pct TEXT NOT NULL,
            recorded_on TEXT NOT NULL,
            recorded_by TEXT NOT NULL,
            notes TEXT NOT NULL DEFAULT ''
        );
        CREATE INDEX environment_readings_idx
            ON environment_readings (location, recorded_on, id);
        ALTER TABLE procedures ADD COLUMN temp_min_c TEXT;
        ALTER TABLE procedures ADD COLUMN temp_max_c TEXT;
        ALTER TABLE procedures ADD COLUMN humidity_min_pct TEXT;
        ALTER TABLE procedures ADD COLUMN humidity_max_pct TEXT;
        ALTER TABLE procedures ADD COLUMN env_policy TEXT NOT NULL DEFAULT 'warn'
            CHECK (env_policy IN ('off', 'warn', 'block'));
        """,
    ),
    (
        23,
        "actor registry and lab settings",
        """
        CREATE TABLE actors (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            role TEXT NOT NULL CHECK (role IN ('admin', 'technician', 'reviewer', 'auditor')),
            active INTEGER NOT NULL DEFAULT 1
        );
        CREATE TABLE lab_settings (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );
        """,
    ),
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
)


def check_contiguous(migrations: tuple[tuple[int, str, str], ...]) -> None:
    versions = [version for version, _name, _sql in migrations]
    expected = list(range(1, len(migrations) + 1))
    if versions != expected:
        raise ValueError(f"migration versions must be contiguous from 1, got {versions}")
