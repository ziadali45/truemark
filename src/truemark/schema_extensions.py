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
)
